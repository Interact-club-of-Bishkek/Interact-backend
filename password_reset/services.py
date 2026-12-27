import logging
import re
import secrets
from datetime import timedelta
from email.mime.image import MIMEImage

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.db.models import Q
from django.template.loader import render_to_string
from django.utils import timezone

from users.models import Volunteer

from .models import PasswordResetCode

logger = logging.getLogger(__name__)

CODE_LIFETIME = timedelta(minutes=15)
MAX_ATTEMPTS = 5           # неверных вводов на один код
MAX_CODES_PER_HOUR = 3     # писем на один аккаунт в час

LOGO_PATH = settings.BASE_DIR / "static/img/pwa/icon-192.png"
LOGO_CID = "logo@interact-club.kg"


def email_configured():
    """Почтовый сервер задан вместе с логином и паролем: без них письма не уходят."""
    return bool(settings.EMAIL_HOST and settings.EMAIL_HOST_USER and settings.EMAIL_HOST_PASSWORD)


def match_accounts(identifier):
    """Активные аккаунты по логину или email, в том числе без почты."""
    identifier = str(identifier or "").strip()
    if not identifier:
        return []
    # в почте не бывает пробелов: их и невидимые символы добавляют автозамена и копирование
    email = re.sub(r"[\s\u200b-\u200f\u2060\ufeff]", "", identifier)
    match = Q(login__iexact=identifier)
    if email:
        match |= Q(email__iexact=email)
    return list(Volunteer.objects.filter(is_active=True).filter(match))


def find_accounts(identifier):
    """То же, но только с почтой: им можно отправить код."""
    return [v for v in match_accounts(identifier) if v.email]


def mask_email(email):
    """aidana@example.com -> a***@example.com: человек узнаёт свой ящик, чужой адрес не раскрываем."""
    name, _, domain = email.rpartition("@")
    return f"{name[:1]}***@{domain}"


def send_code_email(volunteer, code):
    """Письмо с кодом: HTML с логотипом и текстовая версия для программ, которые HTML не показывают."""
    context = {
        "name": volunteer.name or volunteer.login,
        "login": volunteer.login,
        "code": code,
        "minutes": int(CODE_LIFETIME.total_seconds() // 60),
        "logo_cid": LOGO_CID,
    }
    body = (
        f"Здравствуйте, {context['name']}!\n\n"
        f"Код для сброса пароля на сайте Interact Club: {code}\n"
        f"Логин: {volunteer.login}\n\n"
        f"Код действует {context['minutes']} минут. Никому его не сообщайте. "
        f"Если вы не запрашивали сброс, просто проигнорируйте письмо: пароль останется прежним.\n\n"
        f"Interact Club of Bishkek"
    )
    message = EmailMultiAlternatives(f"Код для сброса пароля: {code}", body, None, [volunteer.email])
    message.attach_alternative(render_to_string("email/password_reset.html", context), "text/html")
    # логотип внутри письма, а не ссылкой: внешние картинки почта часто не загружает
    message.mixed_subtype = "related"
    logo = MIMEImage(LOGO_PATH.read_bytes(), "png")
    logo.add_header("Content-ID", f"<{LOGO_CID}>")
    logo.add_header("Content-Disposition", "inline", filename="logo.png")
    message.attach(logo)
    message.send()


def send_code(volunteer):
    """Создаёт код и отправляет письмо. Возвращает False, если превышен лимит писем."""
    hour_ago = timezone.now() - timedelta(hours=1)
    if PasswordResetCode.objects.filter(volunteer=volunteer, created_at__gte=hour_ago).count() >= MAX_CODES_PER_HOUR:
        return False

    code = f"{secrets.randbelow(1_000_000):06d}"
    reset = PasswordResetCode(volunteer=volunteer, email=volunteer.email,
                              expires_at=timezone.now() + CODE_LIFETIME)
    reset.set_code(code)
    reset.save()

    try:
        send_code_email(volunteer, code)
    except Exception:
        # письмо не ушло: не тратим лимит и не отменяем код из прошлого письма
        reset.delete()
        raise

    # старые коды больше не действуют
    PasswordResetCode.objects.filter(volunteer=volunteer, used_at__isnull=True).exclude(pk=reset.pk).update(
        used_at=timezone.now())
    logger.info("Password reset code sent to volunteer %s", volunteer.pk)
    return True


def confirm_code(identifier, code, new_password):
    """Проверяет код и меняет пароль. Возвращает волонтёра или None."""
    code = (code or "").strip()
    for volunteer in find_accounts(identifier):
        reset = PasswordResetCode.objects.filter(volunteer=volunteer).first()
        if not reset or not reset.is_usable:
            continue
        if reset.check_code(code):
            volunteer.set_password(new_password)
            # пароль выбрал сам волонтёр: в админке его больше не показываем
            volunteer.visible_password = ""
            volunteer.save(update_fields=["password", "visible_password"])
            reset.used_at = timezone.now()
            reset.save(update_fields=["used_at"])
            return volunteer
        reset.attempts += 1
        reset.save(update_fields=["attempts"])
    return None
