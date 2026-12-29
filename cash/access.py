"""Кто что видит в кассе: президент и администраторы всё, куратор только свои записи."""
from rest_framework.permissions import BasePermission

from directions.models import VolunteerDirection
from interact.permissions import is_management

from .models import CashEntry


def is_curator(user):
    return user.role == "curator" or VolunteerDirection.objects.filter(responsible=user).exists()


class CanKeepCash(BasePermission):
    message = "Кассу ведут кураторы и президент клуба."

    def has_permission(self, request, view):
        user = request.user
        return user.is_authenticated and (is_management(user) or is_curator(user))


def visible_entries(user):
    entries = CashEntry.objects.select_related("created_by")
    return entries if is_management(user) else entries.filter(created_by=user)
