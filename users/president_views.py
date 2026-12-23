"""
API кабинета президента (/president-panel/): рубильники сайта и управление волонтёрами.

Доступ: президент, администратор и суперпользователь (interact.permissions.IsManagement).
"""
from logs.audit import audited_update
from django.db.models import Q
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from interact.permissions import IsManagement

from django.utils import timezone
from django.utils.dateparse import parse_datetime

from points_window.models import PointsWindow
from points_window.services import as_dict, clear_past_deadlines

from .models import AppSettings, Volunteer

# Рубильники, которые можно переключать из кабинета президента
SETTINGS_FIELDS = {
    "is_registration_open": "Регистрация на сайте",
    "is_direction_selection_open": "Выбор направлений",
    "is_points_submission_open": "Отправка отчётов (баллов)",
    "is_modal_menu_open": "Модальное окно на сайте",
}

# Роли, которые нельзя выдать или отнять без прав администратора
PROTECTED_ROLES = ("admin",)


def _can_manage_protected(user):
    return user.is_superuser or getattr(user, "role", "") == "admin"


# Сроки баллов (points_window): ключ API -> поле PointsWindow
WINDOW_DEADLINES = {
    "points_submission_deadline": "submission_deadline",
    "points_review_deadline": "review_deadline",
}


def _parse_deadline(value):
    """'2026-12-31T18:00' (время Бишкека) или ISO со смещением; пусто/None — без дедлайна."""
    if value in (None, ""):
        return None
    if not isinstance(value, str):
        raise ValueError
    dt = parse_datetime(value)
    if dt is None:
        raise ValueError
    if timezone.is_naive(dt):
        dt = timezone.make_aware(dt)
    return dt


class PresidentSettingsView(APIView):
    permission_classes = [IsManagement]

    def _payload(self, settings):
        return {
            "settings": [
                {"key": key, "label": label, "value": getattr(settings, key)}
                for key, label in SETTINGS_FIELDS.items()
            ],
            "points": as_dict(settings),
        }

    def get(self, request):
        return Response(self._payload(AppSettings.get_settings()))

    def patch(self, request):
        settings = AppSettings.get_settings()
        window = PointsWindow.get()
        changed, window_changed = [], []
        for key, value in request.data.items():
            if key in WINDOW_DEADLINES:
                try:
                    dt = _parse_deadline(value)
                except ValueError:
                    return Response({"error": "Неверная дата дедлайна"}, status=status.HTTP_400_BAD_REQUEST)
                setattr(window, WINDOW_DEADLINES[key], dt)
                window_changed.append(WINDOW_DEADLINES[key])
                continue
            if key == "is_points_review_open":
                if not isinstance(value, bool):
                    return Response({"error": f"{key}: нужно true или false"}, status=status.HTTP_400_BAD_REQUEST)
                window.is_review_open = value
                window_changed.append("is_review_open")
                continue
            if key not in SETTINGS_FIELDS:
                return Response({"error": f"Неизвестная настройка: {key}"}, status=status.HTTP_400_BAD_REQUEST)
            if not isinstance(value, bool):
                return Response({"error": f"{key}: нужно true или false"}, status=status.HTTP_400_BAD_REQUEST)
            setattr(settings, key, value)
            changed.append(key)
        if changed:
            settings.save(update_fields=changed)
        if window_changed:
            window.save(update_fields=window_changed)
        # Включили вручную при уже прошедшем дедлайне — старый дедлайн убираем
        reopened = ("is_points_submission_open" in changed and settings.is_points_submission_open) \
            or ("is_review_open" in window_changed and window.is_review_open)
        if reopened:
            window = clear_past_deadlines(settings, window)
        return Response(self._payload(settings))


def _volunteer_row(v):
    return {
        "id": v.id,
        "name": v.name or "",
        "login": v.login,
        "phone_number": v.phone_number or "",
        "email": v.email or "",
        "role": v.role,
        "role_display": v.get_role_display(),
        "point": str(v.point),
        "is_active": v.is_active,
        "is_superuser": v.is_superuser,
        "directions": [d.name for d in v.direction.all()],
        "last_login": v.last_login.isoformat() if v.last_login else None,
    }


class PresidentVolunteerListView(APIView):
    """Список волонтёров с поиском. ?q=…&status=active|inactive|all&role=…&offset=0&limit=50"""
    permission_classes = [IsManagement]

    def get(self, request):
        qs = Volunteer.objects.prefetch_related("direction").order_by("name", "id")
        q = (request.query_params.get("q") or "").strip()
        if q:
            qs = qs.filter(Q(name__icontains=q) | Q(login__icontains=q) |
                           Q(phone_number__icontains=q) | Q(email__icontains=q))
        status_filter = request.query_params.get("status", "active")
        if status_filter == "active":
            qs = qs.filter(is_active=True)
        elif status_filter == "inactive":
            qs = qs.filter(is_active=False)
        role = request.query_params.get("role")
        if role:
            qs = qs.filter(role=role)

        try:
            offset = max(int(request.query_params.get("offset", 0)), 0)
            limit = min(max(int(request.query_params.get("limit", 50)), 1), 200)
        except ValueError:
            return Response({"error": "offset и limit должны быть числами"}, status=status.HTTP_400_BAD_REQUEST)

        total = qs.count()
        rows = [_volunteer_row(v) for v in qs[offset:offset + limit]]
        return Response({
            "count": total,
            "results": rows,
            "roles": [{"value": k, "label": l} for k, l in Volunteer.ROLE_CHOICES],
            "can_manage_admins": _can_manage_protected(request.user),
        })


class PresidentVolunteerUpdateView(APIView):
    """Включить/отключить волонтёра или сменить роль. PATCH {"is_active": bool, "role": str}"""
    permission_classes = [IsManagement]

    def patch(self, request, pk):
        try:
            volunteer = Volunteer.objects.get(pk=pk)
        except Volunteer.DoesNotExist:
            return Response({"error": "Волонтёр не найден"}, status=status.HTTP_404_NOT_FOUND)

        user = request.user
        if volunteer.pk == user.pk:
            return Response({"error": "Свой аккаунт здесь менять нельзя"}, status=status.HTTP_400_BAD_REQUEST)
        protected = volunteer.is_superuser or volunteer.role in PROTECTED_ROLES
        if protected and not _can_manage_protected(user):
            return Response({"error": "Аккаунты администраторов меняет только администратор"},
                            status=status.HTTP_403_FORBIDDEN)

        fields = []
        if "is_active" in request.data:
            value = request.data["is_active"]
            if not isinstance(value, bool):
                return Response({"error": "is_active: нужно true или false"}, status=status.HTTP_400_BAD_REQUEST)
            volunteer.is_active = value
            fields.append("is_active")
        if "role" in request.data:
            role = request.data["role"]
            if role not in dict(Volunteer.ROLE_CHOICES):
                return Response({"error": "Неизвестная роль"}, status=status.HTTP_400_BAD_REQUEST)
            if role in PROTECTED_ROLES and not _can_manage_protected(user):
                return Response({"error": "Роль администратора выдаёт только администратор"},
                                status=status.HTTP_403_FORBIDDEN)
            volunteer.role = role
            fields.append("role")
        if not fields:
            return Response({"error": "Нечего менять"}, status=status.HTTP_400_BAD_REQUEST)

        # update_fields: save() волонтёра сам повышает кураторов до роли «Куратор»,
        # а здесь президент явно задаёт роль, поэтому пишем только нужные поля
        audited_update(Volunteer.objects.filter(pk=volunteer.pk), **{f: getattr(volunteer, f) for f in fields})
        volunteer.refresh_from_db()
        return Response(_volunteer_row(volunteer))
