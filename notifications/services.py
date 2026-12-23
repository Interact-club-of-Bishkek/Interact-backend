"""
Push-уведомления в приложении (Web Push).

Ключ сервера лежит в VAPID_PRIVATE_KEY (создать: manage.py generate_vapid_key).
Пока он пуст, уведомления выключены и кнопка на сайте не показывается.
Отправка идёт в фоновых потоках, чтобы запрос не ждал серверы Apple и Google.
"""
import base64
import json
import logging
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from functools import lru_cache
from urllib.parse import urlsplit

from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from django.conf import settings
from django.db import connection, transaction
from django.urls import reverse
from django.utils import timezone
from py_vapid import Vapid
from pywebpush import WebPushException, webpush

from .models import PushSubscription

logger = logging.getLogger(__name__)

HOME_URL = "/login/"  # сам отправляет вошедшего в его кабинет по роли
TTL = 24 * 60 * 60    # сколько хранить уведомление, если телефон выключен

# Сервер сам обращается по адресу из подписки, поэтому принимаем только
# настоящие push-серверы браузеров, а не любой адрес из запроса.
PUSH_HOSTS = ("fcm.googleapis.com", "android.googleapis.com", "updates.push.services.mozilla.com")
PUSH_HOST_SUFFIXES = (".push.apple.com", ".notify.windows.com", ".push.services.mozilla.com")

_pool = ThreadPoolExecutor(max_workers=8, thread_name_prefix="push")


@lru_cache
def _public_key(private_key):
    key = Vapid.from_string(private_key).public_key.public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)
    return base64.urlsafe_b64encode(key).rstrip(b"=").decode()


def public_key():
    """Открытый ключ для браузера или пустая строка, если уведомления выключены."""
    return _public_key(settings.VAPID_PRIVATE_KEY) if settings.VAPID_PRIVATE_KEY else ""


def push_context(request):
    return {"PUSH_PUBLIC_KEY": public_key()}


def is_push_endpoint(url):
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        return False
    host = parts.hostname or ""
    return (parts.scheme == "https" and port in (None, 443) and not parts.username
            and (host in PUSH_HOSTS or host.endswith(PUSH_HOST_SUFFIXES)))


# ---------- отправка ----------

def send(subscriptions, title, text="", url=HOME_URL):
    """Ставит уведомление в очередь. Возвращает число людей, которым оно уйдёт."""
    if not settings.VAPID_PRIVATE_KEY:
        return 0
    targets = list(subscriptions.filter(volunteer__is_active=True)
                   .values("pk", "volunteer_id", "endpoint", "p256dh", "auth"))
    payload = json.dumps({"title": title, "body": text, "url": url}, ensure_ascii=False)

    def enqueue():
        for target in targets:
            _pool.submit(_deliver, target, payload)

    transaction.on_commit(enqueue)
    return len({target["volunteer_id"] for target in targets})


def _deliver(target, payload):
    try:
        webpush(
            {"endpoint": target["endpoint"], "keys": {"p256dh": target["p256dh"], "auth": target["auth"]}},
            data=payload.encode(),
            vapid_private_key=settings.VAPID_PRIVATE_KEY,
            vapid_claims={"sub": settings.VAPID_CONTACT},
            ttl=TTL,
            timeout=10,
        )
    except WebPushException as exc:
        status = getattr(exc.response, "status_code", None)
        if status in (404, 410):
            # Приложение удалили или уведомления выключили
            _forget(target["pk"])
        else:
            logger.warning("Push не доставлен (подписка %s, ответ %s)", target["pk"], status)
    except Exception as exc:  # сеть, битые ключи: одна подписка не должна мешать остальным
        logger.warning("Push не доставлен (подписка %s): %s", target["pk"], type(exc).__name__)


def _forget(pk):
    PushSubscription.objects.filter(pk=pk).delete()
    if not connection.in_atomic_block:
        connection.close()  # поток живёт долго, соединение с базой за собой закрываем


# ---------- события ----------

def _format_points(value):
    return f"{value.normalize():f}".replace(".", ",")


def notify_points_awarded(submissions):
    """Начислены баллы. Несколько отчётов одного человека приходят одним уведомлением."""
    if not settings.VAPID_PRIVATE_KEY:
        return
    by_volunteer = defaultdict(list)
    for sub in submissions:
        points = sub.points_awarded
        if points is None:
            points = sub.task.points * (sub.quantity or 1)
        points = Decimal(str(points))
        if points > 0:
            by_volunteer[sub.volunteer_id].append((points, sub.task.title))

    for volunteer_id, items in by_volunteer.items():
        total = sum(points for points, _ in items)
        text = items[0][1] if len(items) == 1 else f"Принято отчётов: {len(items)}"
        send(PushSubscription.objects.filter(volunteer_id=volunteer_id),
             f"Начислено баллов: {_format_points(total)}", text)


def on_project_saved(sender, instance, created, raw=False, **kwargs):
    if raw or not created or instance.is_archived or instance.time_end < timezone.now():
        return
    start = timezone.localtime(instance.time_start)
    send(PushSubscription.objects.all(), f"Новый проект: {instance.name}",
         f"{start:%d.%m.%Y в %H:%M}, {instance.address}",
         reverse("project-details-html", kwargs={"slug": instance.slug}))
