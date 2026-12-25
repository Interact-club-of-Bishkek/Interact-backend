from datetime import timedelta

from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework import mixins, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from interact.permissions import IsClubMember, IsManagement, is_management
from notifications.services import send

from .models import Appeal
from .serializers import AppealSerializer, ReplySerializer

SHOWN = 300
DAILY_LIMIT = 5  # анонимность не должна превращать книгу в спам


class AppealViewSet(mixins.CreateModelMixin, mixins.DestroyModelMixin, viewsets.GenericViewSet):
    """
    Книга жалоб и идей. Участник клуба пишет и видит только свои обращения,
    президент видит все, отвечает и удаляет лишнее.
    """

    serializer_class = AppealSerializer
    permission_classes = [IsClubMember]

    def get_queryset(self):
        appeals = Appeal.objects.select_related("author")
        return appeals if is_management(self.request.user) else appeals.filter(author=self.request.user)

    def list(self, request):
        return Response(self.get_serializer(self.get_queryset()[:SHOWN], many=True).data)

    def perform_create(self, serializer):
        day_ago = timezone.now() - timedelta(days=1)
        if Appeal.objects.filter(author=self.request.user, created_at__gt=day_ago).count() >= DAILY_LIMIT:
            raise ValidationError({"detail": f"За сутки можно отправить не больше {DAILY_LIMIT} обращений."})
        serializer.save(author=self.request.user)

    def perform_destroy(self, appeal):
        if appeal.status != "new" and not is_management(self.request.user):
            raise ValidationError({"detail": "Президент уже ответил, удалить обращение нельзя."})
        appeal.delete()

    @action(detail=True, methods=["post"], permission_classes=[IsManagement])
    def reply(self, request, pk=None):
        appeal = self.get_object()
        before = (appeal.status, appeal.reply)
        serializer = ReplySerializer(appeal, data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        if (appeal.status, appeal.reply) != before:
            send(get_user_model().objects.filter(pk=appeal.author_id), f"Ответ президента: {appeal.title}",
                 f"{appeal.get_status_display()}. {appeal.reply}".strip())
        return Response(self.get_serializer(appeal).data)
