from django.contrib.auth import get_user_model
from django.db import transaction
from django.shortcuts import render
from django.utils import timezone
from rest_framework import mixins, serializers, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from interact.images import to_jpeg
from interact.permissions import MANAGEMENT_ROLES, IsClubMember, IsManagement, is_management
from notifications.services import send

from .models import ClubPhoto

THUMB_SIDE = 640
PENDING_LIMIT = 50  # сколько фото одного человека могут ждать проверки
SHOWN = 300


class ClubPhotoSerializer(serializers.ModelSerializer):
    # Не ImageField: он не принимает HEIC с iPhone, проверяет и переводит в JPEG to_jpeg()
    image = serializers.FileField(write_only=True)
    url = serializers.FileField(source="image", read_only=True)
    thumb = serializers.FileField(read_only=True)
    author = serializers.SerializerMethodField()
    approved = serializers.SerializerMethodField()

    class Meta:
        model = ClubPhoto
        fields = ("id", "image", "url", "thumb", "author", "approved", "created_at")

    def get_author(self, photo):
        return (photo.author.name or photo.author.login) if photo.author else ""

    def get_approved(self, photo):
        return photo.approved_at is not None

    def validate_image(self, upload):
        try:
            return to_jpeg(upload)
        except ValueError:
            raise serializers.ValidationError("Не получилось открыть фото. Выберите другое, лучше JPG или PNG.")

    def create(self, data):
        return super().create({**data, "thumb": to_jpeg(data["image"], THUMB_SIDE)})


class ReviewSerializer(serializers.Serializer):
    ids = serializers.ListField(child=serializers.IntegerField(), allow_empty=False, max_length=SHOWN)
    approve = serializers.BooleanField()


class ClubPhotoViewSet(mixins.CreateModelMixin, mixins.DestroyModelMixin, viewsets.GenericViewSet):
    """
    Фото клуба в кабинетах. Участник клуба присылает фото, видит и удаляет только свои.
    Президент видит все, одобряет, отклоняет и удаляет.
    """

    serializer_class = ClubPhotoSerializer
    permission_classes = [IsClubMember]

    def get_queryset(self):
        photos = ClubPhoto.objects.select_related("author")
        return photos if is_management(self.request.user) else photos.filter(author=self.request.user)

    def list(self, request):
        """Для президента: ?pending=1 — ждут проверки, ?approved=1 — все на сайте. Без параметров — свои фото."""
        photos = self.get_queryset()
        if not is_management(request.user):
            pass
        elif request.query_params.get("pending"):
            photos = photos.pending().order_by("created_at", "pk")
        elif request.query_params.get("approved"):
            photos = photos.public()
        else:
            photos = photos.filter(author=request.user)
        return Response(self.get_serializer(photos[:SHOWN], many=True).data)

    def perform_create(self, serializer):
        user = self.request.user
        if is_management(user):
            serializer.save(author=user, approved_at=timezone.now())  # сам себя президент не проверяет
            return
        pending = ClubPhoto.objects.pending()
        if pending.filter(author=user).count() >= PENDING_LIMIT:
            raise ValidationError({"detail": f"На проверке уже {PENDING_LIMIT} Ваших фото. Дождитесь ответа президента."})
        first = not pending.exists()
        serializer.save(author=user)
        if first:  # дальше очередь видна в панели, уведомление о каждом фото только мешало бы
            send(get_user_model().objects.filter(role__in=MANAGEMENT_ROLES),
                 "Новые фото ждут одобрения", "Посмотрите их в своей панели, раздел «Фото клуба».")

    @action(detail=False, methods=["post"], permission_classes=[IsManagement])
    def review(self, request):
        """Одобрить или отклонить фото. Отклонённые удаляются вместе с файлами."""
        serializer = ReviewSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        with transaction.atomic():
            photos = list(ClubPhoto.objects.pending().filter(pk__in=serializer.validated_data["ids"])
                          .select_for_update())
            for photo in photos:
                if serializer.validated_data["approve"]:
                    photo.approved_at = timezone.now()
                    photo.save(update_fields=["approved_at"])
                else:
                    photo.delete()
            # Автору пишем один раз, когда проверены все его фото
            authors = {photo.author_id for photo in photos if photo.author_id}
            waiting = ClubPhoto.objects.pending().filter(author__in=authors).values("author")
            send(get_user_model().objects.filter(pk__in=authors).exclude(pk__in=waiting),
                 "Президент проверил Ваши фото", "Одобренные фото уже на сайте.", "/photos/")
        return Response({"reviewed": len(photos)})


def photos_page(request):
    """Публичная страница: все одобренные фото подряд."""
    return render(request, "main_page/photos.html", {"photos": ClubPhoto.objects.public()})
