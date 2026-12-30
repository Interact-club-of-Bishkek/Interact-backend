from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers, status
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from sponsors.views import BaseViewSet, TeamViewSet

from .models import TeamTask
from .services import notify_assignee


class TaskInputSerializer(serializers.ModelSerializer):
    class Meta:
        model = TeamTask
        fields = ["title", "note", "status", "deadline", "assignee"]
        extra_kwargs = {"note": {"max_length": 1000}}

    def validate_deadline(self, value):
        if value and value != getattr(self.instance, "deadline", None) and value < timezone.localdate():
            raise serializers.ValidationError("Срок уже прошёл. Выберите сегодня или позже.")
        return value


class TaskViewSet(BaseViewSet):
    """
    Доска задач мини-команды.

    Ставит, меняет и удаляет задачи мини-куратор и те, кто выше. Участник двигает свои задачи
    и берёт свободные. В ответ приходит вся мини-команда, как и в остальных запросах кабинета.
    """

    def get_queryset(self):
        return TeamTask.objects.filter(miniteam__in=self.access.teams()).select_related("miniteam")

    def _locked(self, pk):
        """Под замком, чтобы свободную задачу не взяли двое."""
        return get_object_or_404(self.get_queryset().select_for_update(of=("self",)), pk=pk)

    def _respond(self, team_id, code=status.HTTP_200_OK):
        return TeamViewSet(request=self.request)._team_response(team_id, code)

    def _save(self, serializer, team, **extra):
        serializer.is_valid(raise_exception=True)
        task = serializer.instance
        before = (task.assignee_id, task.deadline) if task else (None, None)
        person = serializer.validated_data.get("assignee")
        if person and person.pk != before[0] and not team.memberships.filter(volunteer=person).exists():
            raise ValidationError({"assignee": "Сначала добавьте волонтёра в мини-команду."})
        task = serializer.save(**extra)
        if (task.assignee_id, task.deadline) != before:
            notify_assignee(task, self.request.user)

    @transaction.atomic
    def create(self, request):
        team_id = str(request.data.get("team") or "")
        team = get_object_or_404(self.access.teams(), pk=team_id if team_id.isdigit() else None)
        self.allow(self.access.lead(team), "Задачи ставит мини-куратор или куратор.")
        self._save(TaskInputSerializer(data=request.data), team, miniteam=team, created_by=request.user)
        return self._respond(team.pk, status.HTTP_201_CREATED)

    @transaction.atomic
    def partial_update(self, request, pk=None):
        task = self._locked(pk)
        team = task.miniteam
        if not self.access.lead(team):
            self.allow(set(request.data) == {"status"}, "Менять задачу может мини-куратор или куратор.")
            self.allow(task.assignee_id == request.user.pk, "Эту задачу делает другой человек.")
        self._save(TaskInputSerializer(task, data=request.data, partial=True), team)
        return self._respond(team.pk)

    @action(detail=True, methods=["post"])
    @transaction.atomic
    def take(self, request, pk=None):
        """Взять свободную задачу себе."""
        task = self._locked(pk)
        self.allow(self.access.member(task.miniteam), "Задачу может взять только участник мини-команды.")
        if task.assignee_id or task.status == TeamTask.Status.DONE:
            raise ValidationError({"detail": "Эту задачу уже взяли. Обновите страницу."})
        task.assignee, task.status = request.user, TeamTask.Status.DOING
        task.save()
        return self._respond(task.miniteam_id)

    @transaction.atomic
    def destroy(self, request, pk=None):
        task = self._locked(pk)
        self.allow(self.access.lead(task.miniteam), "Удалить задачу может мини-куратор или куратор.")
        task.delete()
        return self._respond(task.miniteam_id)
