from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db.models import Count, Exists, OuterRef, Q
from django.utils import timezone
from rest_framework import mixins, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import BasePermission
from rest_framework.response import Response

from interact.permissions import IsManagement, is_management
from notifications.services import club_members, send

from .models import Idea, IdeaVote
from .serializers import IdeaSerializer, ReplySerializer, VoteSerializer

SHOWN = 300
DAILY_LIMIT = 5  # анонимность не должна превращать ящик в спам


class IsClubMember(BasePermission):
    message = "Ящик идей открыт для тех, кого приняли в клуб."

    def has_permission(self, request, view):
        user = request.user
        return user.is_authenticated and (is_management(user) or club_members().filter(pk=user.pk).exists())


class IdeaViewSet(mixins.CreateModelMixin, mixins.DestroyModelMixin, viewsets.GenericViewSet):
    """
    Ящик идей. Участники клуба предлагают и голосуют, президент отвечает и удаляет лишнее.
    Идею «только президенту» видят президент и сам автор.
    """

    serializer_class = IdeaSerializer
    permission_classes = [IsClubMember]

    def get_queryset(self):
        user = self.request.user
        ideas = Idea.objects.select_related("author").annotate(
            vote_count=Count("votes"), voted=Exists(IdeaVote.objects.filter(idea=OuterRef("pk"), volunteer=user)))
        return ideas if is_management(user) else ideas.filter(Q(is_private=False) | Q(author=user))

    def list(self, request):
        return Response(self.get_serializer(self.get_queryset()[:SHOWN], many=True).data)

    def perform_create(self, serializer):
        day_ago = timezone.now() - timedelta(days=1)
        if Idea.objects.filter(author=self.request.user, created_at__gt=day_ago).count() >= DAILY_LIMIT:
            raise ValidationError({"detail": f"За сутки можно предложить не больше {DAILY_LIMIT} идей."})
        serializer.save(author=self.request.user)

    def create(self, request):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        self.perform_create(serializer)
        return Response(self.get_serializer(self.get_queryset().get(pk=serializer.instance.pk)).data, status=201)

    def perform_destroy(self, idea):
        user = self.request.user
        if not is_management(user):
            if idea.author_id != user.pk:
                raise PermissionDenied("Удалить можно только свою идею.")
            if idea.status != "new":
                raise ValidationError({"detail": "Президент уже ответил на идею, удалить её нельзя."})
        idea.delete()

    @action(detail=True, methods=["post"])
    def vote(self, request, pk=None):
        idea = self.get_object()
        serializer = VoteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        if serializer.validated_data["voted"]:
            IdeaVote.objects.get_or_create(idea=idea, volunteer=request.user)
        else:
            IdeaVote.objects.filter(idea=idea, volunteer=request.user).delete()
        return Response(self.get_serializer(self.get_object()).data)

    @action(detail=True, methods=["post"], permission_classes=[IsManagement])
    def reply(self, request, pk=None):
        idea = self.get_object()
        before = (idea.status, idea.reply)
        serializer = ReplySerializer(idea, data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        if (idea.status, idea.reply) != before:
            send(get_user_model().objects.filter(pk=idea.author_id), f"Ваша идея: {idea.title}",
                 f"{idea.get_status_display()}. {idea.reply}".strip())
        return Response(self.get_serializer(idea).data)
