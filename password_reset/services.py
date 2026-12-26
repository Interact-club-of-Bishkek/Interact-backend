import logging
import secrets
from datetime import timedelta

from django.conf import settings
from django.core.mail import send_mail
from django.db.models import Q
from django.utils import timezone

from users.models import Volunteer

from .models import PasswordResetCode

logger = logging.getLogger(__name__)

CODE_LIFETIME = timedelta(minutes=15)
MAX_ATTEMPTS = 5           # неверных вводов на один код
MAX_CODES_PER_HOUR = 3     # писем на один аккаунт в час


def email_configured():
    """Почтовый сервер задан вместе с логином и паролем: без них письма не уходят."""
    return bool(settings.EMAIL_HOST and settings.EMAIL_HOST_USER and settings.EMAIL_HOST_PASSWORD)


def find_accounts(identifier):
    """Активные аккаунты с почтой по логину или email."""
    identifier = (identifier or "").strip()
    if not identifier:
        return []
    qs = Volunteer.objects.filter(is_active=True).exclude(email__isnull=True).exclude(email="")
    return list(qs.filter(Q(login__iexact=identifier) | Q(email__iexact=identifier)))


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

    minutes = int(CODE_LIFETIME.total_seconds() // 60)
    body = (
        f"Здравствуйте, {volunteer.name or volunteer.login}!\n\n"
        f"Код для сброса пароля на сайте Interact Club: {code}\n"
        f"Логин: {volunteer.login}\n\n"
        f"Код действует {minutes} минут. Если вы не запрашивали сброс, просто проигнорируйте письмо: "
        f"пароль останется прежним.\n\n"
        f"Interact Club of Bishkek"
    )
    try:
        send_mail(f"Код для сброса пароля: {code}", body, None, [volunteer.email], fail_silently=False)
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
