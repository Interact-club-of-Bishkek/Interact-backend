from collections import Counter

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from interact.permissions import IsClubMember, IsManagement, is_management
from logs.audit import audited_update
from notifications.services import send

from .models import LeavingForm
from .serializers import DecisionSerializer, LeavingFormSerializer, ManagedLeavingFormSerializer


class CanLeave(IsClubMember):
    """Президента и администраторов анкета не касается: свой аккаунт они отключить не могут."""

    message = "Анкета ухода открыта для участников клуба."

    def has_permission(self, request, view):
        return super().has_permission(request, view) and not is_management(request.user)


class MyLeavingFormView(APIView):
    """Анкета самого участника: посмотреть, отправить, забрать, пока президент не решил."""

    permission_classes = [CanLeave]

    def open_forms(self):
        return LeavingForm.objects.filter(volunteer=self.request.user, status="new")

    def get(self, request):
        form = self.open_forms().first()
        return Response({"form": LeavingFormSerializer(form).data if form else None})

    def post(self, request):
        serializer = LeavingFormSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            with transaction.atomic():
                serializer.save(volunteer=request.user)
        except IntegrityError:  # одна открытая анкета на человека, даже при двойном нажатии
            raise ValidationError({"detail": "Анкета уже отправлена."})
        return Response({"form": serializer.data}, status=201)

    def delete(self, request):
        self.open_forms().delete()
        return Response(status=204)


class LeavingFormListView(APIView):
    """Все анкеты для президента и счёт причин. Кто остался, в причины ухода не входит."""

    permission_classes = [IsManagement]

    def get(self, request):
        forms = LeavingForm.objects.select_related("volunteer").prefetch_related("volunteer__direction")
        items = ManagedLeavingFormSerializer(forms, many=True).data
        counts = Counter(item["reason"] for item in items if item["status"] != "stayed")
        return Response({"items": items, "reasons": [
            {"key": key, "count": counts[key]} for key in sorted(dict(LeavingForm.REASONS), key=lambda k: -counts[k])]})


class LeavingFormDecisionView(APIView):
    """Решение президента. «Ушёл» отключает вход, баллы и история остаются. «Остался» только закрывает анкету."""

    permission_classes = [IsManagement]

    @transaction.atomic
    def post(self, request, pk):
        serializer = DecisionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        form = get_object_or_404(LeavingForm.objects.select_for_update(), pk=pk)
        if form.status != "new":
            raise ValidationError({"detail": "Решение по этой анкете уже принято."})
        person = get_user_model().objects.filter(pk=form.volunteer_id)
        form.status = serializer.validated_data["status"]
        form.closed_at = timezone.now()
        if form.status == "left":
            # Роль могли сменить после отправки анкеты
            if is_management(form.volunteer):
                raise PermissionDenied("Аккаунт администрации отключается только в разделе «Волонтёры».")
            audited_update(person, is_active=False)
        else:
            send(person, "Вы остаётесь в клубе", "Президент закрыл Вашу анкету ухода.")
        form.save(update_fields=["status", "closed_at"])
        return Response(ManagedLeavingFormSerializer(form).data)
