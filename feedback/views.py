from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db.models import Count, Exists, OuterRef, Q
from django.utils import timezone
from rest_framework import mixins, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response

from interact.permissions import IsClubMember, IsManagement, is_management
from notifications.services import send

from .models import Appeal, AppealVote
from .serializers import AppealSerializer, ReplySerializer, VoteSerializer

SHOWN = 300
DAILY_LIMIT = 5  # анонимность не должна превращать книгу в спам


class AppealViewSet(mixins.CreateModelMixin, mixins.DestroyModelMixin, viewsets.GenericViewSet):
    """
    Книга жалоб и идей. Участник клуба пишет, видит свои и публичные обращения и голосует
    за публичные. Президент видит все, отвечает, скрывает и удаляет лишнее.
    """

    serializer_class = AppealSerializer
    permission_classes = [IsClubMember]

    def get_queryset(self):
        user = self.request.user
        appeals = Appeal.objects.select_related("author").annotate(
            vote_count=Count("votes"), voted=Exists(AppealVote.objects.filter(appeal=OuterRef("pk"), volunteer=user)))
        return appeals if is_management(user) else appeals.filter(Q(is_public=True) | Q(author=user))

    def list(self, request):
        return Response(self.get_serializer(self.get_queryset()[:SHOWN], many=True).data)

    def perform_create(self, serializer):
        day_ago = timezone.now() - timedelta(days=1)
        if Appeal.objects.filter(author=self.request.user, created_at__gt=day_ago).count() >= DAILY_LIMIT:
            raise ValidationError({"detail": f"За сутки можно отправить не больше {DAILY_LIMIT} обращений."})
        serializer.save(author=self.request.user)
        serializer.instance = self.get_queryset().get(pk=serializer.instance.pk)  # в ответе нужны и голоса

    def perform_destroy(self, appeal):
        if not is_management(self.request.user):
            if appeal.author_id != self.request.user.pk:
                raise PermissionDenied("Удалить можно только своё обращение.")
            if appeal.status != "new":
                raise ValidationError({"detail": "Президент уже ответил, удалить обращение нельзя."})
        appeal.delete()

    @action(detail=True, methods=["post"])
    def vote(self, request, pk=None):
        appeal = self.get_object()
        if not appeal.is_public:
            raise ValidationError({"detail": "Голосовать можно только за публичные обращения."})
        serializer = VoteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        if serializer.validated_data["voted"]:
            AppealVote.objects.get_or_create(appeal=appeal, volunteer=request.user)
        else:
            AppealVote.objects.filter(appeal=appeal, volunteer=request.user).delete()
        return Response(self.get_serializer(self.get_object()).data)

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
