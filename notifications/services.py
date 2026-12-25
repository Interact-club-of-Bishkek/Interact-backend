"""
Уведомления: вкладка в кабинете и push на телефон (Web Push).

send() сохраняет уведомление каждому получателю и отправляет push тем, кто его включил.

Ключ сервера лежит в VAPID_PRIVATE_KEY (создать: manage.py generate_vapid_key).
Пока он пуст, push выключен и кнопка на сайте не показывается, вкладка работает.
Отправка идёт в фоновых потоках, чтобы запрос не ждал серверы Apple и Google.
"""
import base64
import json
import logging
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal
from functools import lru_cache
from urllib.parse import urlsplit

from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import connection, transaction
from django.db.models import Q
from django.urls import reverse
from django.utils import timezone
from py_vapid import Vapid
from pywebpush import WebPushException, webpush

from .models import Notification, PushSubscription

logger = logging.getLogger(__name__)

HOME_URL = "/login/"  # сам отправляет вошедшего в его кабинет по роли
TTL = 24 * 60 * 60    # сколько хранить уведомление, если телефон выключен
KEEP = timedelta(days=90)  # сколько уведомление видно во вкладке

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

def club_members(direction_id=None):
    """
    Кому пишет президент: весь клуб или одно направление вместе с его кураторами.
    Зарегистрировавшиеся, но не принятые в клуб (без направления и команды), не в счёт.
    """
    people = get_user_model().objects.filter(is_active=True).exclude(role__in=("president", "admin"))
    if direction_id:
        people = people.filter(Q(direction=direction_id) | Q(responsible_for_directions=direction_id))
    else:
        people = people.filter(Q(direction__isnull=False) | Q(volunteer_commands__isnull=False) | ~Q(role="volunteer"))
    return people.distinct()


def send(people, title, text="", url=""):
    """Сохраняет уведомление каждому человеку и отправляет push на его телефоны. Возвращает число людей."""
    ids = list(people.filter(is_active=True).values_list("pk", flat=True).distinct())
    title, text = title[:300], text[:600]
    Notification.objects.filter(created_at__lt=timezone.now() - KEEP).delete()
    Notification.objects.bulk_create(
        [Notification(volunteer_id=pk, title=title, text=text, url=url) for pk in ids], batch_size=500)

    if not settings.VAPID_PRIVATE_KEY:
        return len(ids)
    targets = list(PushSubscription.objects.filter(volunteer__in=ids).values("pk", "endpoint", "p256dh", "auth"))
    payload = json.dumps({"title": title, "body": text, "url": url or HOME_URL}, ensure_ascii=False)

    def enqueue():
        for target in targets:
            _pool.submit(_deliver, target, payload)

    transaction.on_commit(enqueue)
    return len(ids)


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
        send(get_user_model().objects.filter(pk=volunteer_id),
             f"Начислено баллов: {_format_points(total)}", text)


def on_project_saved(sender, instance, created, raw=False, **kwargs):
    if raw or not instance.just_published or instance.is_archived or instance.time_end < timezone.now():
        return
    start = timezone.localtime(instance.time_start)
    send(get_user_model().objects.all(), f"Новый проект: {instance.name}",
         f"{start:%d.%m.%Y в %H:%M}, {instance.address}",
         reverse("project-details-html", kwargs={"slug": instance.slug}))
