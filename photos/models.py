import uuid

from django.conf import settings
from django.db import models, transaction


def photo_path(instance, filename):
    # Имя нельзя угадать: пока президент не одобрил фото, его адрес знают только автор и администрация
    return f"project_photos/{uuid.uuid4().hex}.jpg"


class ProjectPhotoQuerySet(models.QuerySet):
    def pending(self):
        return self.filter(approved_at=None)

    def public(self):
        """То, что видят посетители сайта: одобренные фото опубликованных проектов, свежие первыми."""
        return self.filter(approved_at__isnull=False, project__is_published=True).order_by("-approved_at", "-pk")


class ProjectPhoto(models.Model):
    """Фото в альбоме проекта. Присылает участник клуба, на сайте оно появляется после одобрения президента."""

    project = models.ForeignKey("projects.Project", on_delete=models.CASCADE, related_name="photos",
                                verbose_name="Проект")
    image = models.ImageField("Фото", upload_to=photo_path)
    thumb = models.ImageField("Уменьшенное фото", upload_to=photo_path)
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, editable=False,
                               related_name="+", verbose_name="Кто прислал")
    created_at = models.DateTimeField("Когда прислали", auto_now_add=True)
    approved_at = models.DateTimeField("Когда одобрили", null=True, blank=True, editable=False, db_index=True)

    objects = ProjectPhotoQuerySet.as_manager()

    class Meta:
        verbose_name = "Фото проекта"
        verbose_name_plural = "Фотоархив проектов"
        ordering = ["-created_at", "-pk"]

    def __str__(self):
        return f"Фото №{self.pk}: {self.project}"


def delete_files(sender, instance, **kwargs):
    """Стираем файлы, только когда удаление точно сохранилось."""
    storage, names = instance.image.storage, [instance.image.name, instance.thumb.name]
    transaction.on_commit(lambda: [storage.delete(name) for name in names if name])
