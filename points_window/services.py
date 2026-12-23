"""
Открыт ли сейчас приём и проверка баллов.

Дедлайн срабатывает «лениво»: при первом обращении после наступления срока
переключатель выключается в базе, поэтому в админке и в кабинете президента
сразу видно «Закрыто». Отдельный планировщик не нужен.
"""
from django.utils import timezone

from interact.permissions import is_management

from .models import PointsWindow

REVIEW_CLOSED_MSG = "Приём баллов кураторами закрыт. Обратитесь к президенту клуба."


def apply_deadlines(app_settings=None, window=None):
    """Закрывает то, у чего наступил дедлайн. Возвращает (app_settings, window)."""
    from users.models import AppSettings  # здесь, чтобы не зациклить импорты моделей

    window = window or PointsWindow.get()
    now = timezone.now()
    if app_settings is not None and app_settings.is_points_submission_open \
            and window.submission_deadline and window.submission_deadline <= now:
        AppSettings.objects.filter(pk=app_settings.pk).update(is_points_submission_open=False)
        app_settings.is_points_submission_open = False
    if window.is_review_open and window.review_deadline and window.review_deadline <= now:
        PointsWindow.objects.filter(pk=window.pk).update(is_review_open=False)
        window.is_review_open = False
    return app_settings, window


def is_review_open():
    _, window = apply_deadlines()
    return window.is_review_open


def review_blocked_for(user):
    """Кураторам и тимлидам проверка закрыта; президент, админ и суперпользователь могут всегда."""
    return not is_management(user) and not is_review_open()


def as_dict(app_settings, window=None):
    """Состояние приёма и проверки баллов для API (с уже применёнными дедлайнами)."""
    app_settings, window = apply_deadlines(app_settings, window)

    def iso(dt):
        return timezone.localtime(dt).isoformat() if dt else None
    return {
        "is_points_submission_open": app_settings.is_points_submission_open,
        "points_submission_deadline": iso(window.submission_deadline),
        "is_points_review_open": window.is_review_open,
        "points_review_deadline": iso(window.review_deadline),
    }


def clear_past_deadlines(app_settings=None, window=None):
    """Переключатель включили вручную, а дедлайн уже прошёл — убираем старый дедлайн,
    иначе приём тут же закроется снова."""
    window = window or PointsWindow.get()
    now = timezone.now()
    changed = []
    if app_settings is not None and app_settings.is_points_submission_open \
            and window.submission_deadline and window.submission_deadline <= now:
        window.submission_deadline = None
        changed.append("submission_deadline")
    if window.is_review_open and window.review_deadline and window.review_deadline <= now:
        window.review_deadline = None
        changed.append("review_deadline")
    if changed:
        window.save(update_fields=changed)
    return window
