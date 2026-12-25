"""Общие проверки ролей и DRF-permissions для всего проекта."""
import hmac
import os

from rest_framework.permissions import SAFE_METHODS, BasePermission

MANAGEMENT_ROLES = ("admin", "president")
SUBMISSION_REVIEWER_ROLES = ("admin", "bailiff_activity", "president", "curator")


def is_management(user):
    """Суперпользователь, администратор или президент клуба."""
    if not user or not user.is_authenticated:
        return False
    return user.is_superuser or getattr(user, "role", "") in MANAGEMENT_ROLES


def is_submission_reviewer(user):
    """Роли, которые могут проверять отчёты волонтёров и менять баллы."""
    if not user or not user.is_authenticated:
        return False
    return user.is_superuser or getattr(user, "role", "") in SUBMISSION_REVIEWER_ROLES


def has_valid_bot_token(request):
    """Запрос от нашего Telegram-бота: заголовок X-Bot-Token совпадает с BOT_API_TOKEN."""
    expected = os.getenv("BOT_API_TOKEN")
    provided = request.headers.get("X-Bot-Token")
    if not expected or not provided:
        return False
    return hmac.compare_digest(expected, provided)


class IsClubMember(BasePermission):
    """Принятые в клуб волонтёры, кураторы и администрация. Просто зарегистрироваться недостаточно."""

    message = "Раздел открыт для тех, кого приняли в клуб."

    def has_permission(self, request, view):
        from notifications.services import club_members  # здесь, чтобы не зациклить импорты

        user = request.user
        return user.is_authenticated and (is_management(user) or club_members().filter(pk=user.pk).exists())


class IsManagement(BasePermission):
    message = "Действие доступно только администрации клуба."

    def has_permission(self, request, view):
        return is_management(request.user)


class IsManagementOrReadOnly(BasePermission):
    message = "Изменять данные может только администрация клуба."

    def has_permission(self, request, view):
        return request.method in SAFE_METHODS or is_management(request.user)


class IsManagementOrBot(BasePermission):
    message = "Нужна авторизация администратора или токен бота."

    def has_permission(self, request, view):
        return is_management(request.user) or has_valid_bot_token(request)
