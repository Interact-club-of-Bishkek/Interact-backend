"""
Архив заявок в команды: заявка в архиве, если для неё есть запись здесь.

Статус самой заявки не меняется, поэтому из архива она возвращается туда же, где была.
Отдельное приложение, потому что у commands нет миграций в репозитории и добавить колонку
в commands.Application нельзя. У заявок в наборы своё поле: RecruitmentApplication.is_archived.
"""
from django.conf import settings
from django.db import models


class ArchivedCommandApplication(models.Model):
    application = models.OneToOneField(
        "commands.Application",
        on_delete=models.CASCADE,
        related_name="archive_entry",
        verbose_name="Заявка",
    )
    archived_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
        verbose_name="Кто отправил в архив",
    )
    archived_at = models.DateTimeField("Когда", auto_now_add=True)

    class Meta:
        verbose_name = "Заявка в архиве"
        verbose_name_plural = "Архив заявок в команды"

    def __str__(self):
        return f"Заявка #{self.application_id} в архиве"
