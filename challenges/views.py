from datetime import timedelta

from django.utils import timezone
from rest_framework import mixins, serializers, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from interact.permissions import IsClubMember, IsManagement
from users.models import ActivityTask, AppSettings

from . import services
from .models import Challenge

HISTORY = 10
MAX_DAYS = 31


class ChallengeSerializer(serializers.ModelSerializer):
    class Meta:
        model = Challenge
        fields = ("title", "description", "task", "goal", "ends_on")

    def validate_ends_on(self, value):
        today = timezone.localdate()
        if not today <= value < today + timedelta(days=MAX_DAYS):
            raise serializers.ValidationError(f"Последний день: от сегодня и не дальше {MAX_DAYS} дней.")
        return value

    def validate(self, data):
        if services.running().exists():
            raise serializers.ValidationError("Уже идёт другой челлендж. Дождитесь его конца или удалите его.")
        return data


class ChallengeViewSet(mixins.DestroyModelMixin, viewsets.GenericViewSet):
    """Президент объявляет и удаляет челленджи, участники клуба видят текущий."""

    queryset = Challenge.objects.select_related("task")
    serializer_class = ChallengeSerializer
    permission_classes = [IsManagement]

    def list(self, request):
        return Response({
            "items": [services.progress(challenge) for challenge in self.get_queryset()[:HISTORY]],
            "tasks": list(ActivityTask.objects.values("id", "title")),
            "is_submission_open": AppSettings.get_settings().is_points_submission_open,
        })

    def create(self, request):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        challenge = serializer.save(starts_on=timezone.localdate(), created_by=request.user)
        services.announce(challenge)
        return Response(services.progress(challenge), status=201)

    @action(detail=False, methods=["get"], permission_classes=[IsClubMember])
    def current(self, request):
        challenge = services.current()
        return Response({"challenge": challenge and services.progress(challenge, request.user)})
