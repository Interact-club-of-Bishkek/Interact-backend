"""
Сроки приёма и проверки баллов.

Переключатель «Отправка отчётов» остаётся в AppSettings.is_points_submission_open,
здесь лежат его дедлайн, а также переключатель и дедлайн проверки отчётов кураторами.
Отдельное приложение, потому что у users на сервере нет рабочих миграций.
"""
from django.db import models


class PointsWindow(models.Model):
    submission_deadline = models.DateTimeField(
        "Дедлайн отправки отчётов", null=True, blank=True,
        help_text="В это время отправка отчётов закроется сама. Пусто — без дедлайна.",
    )
    is_review_open = models.BooleanField("Кураторы могут принимать баллы", default=True)
    review_deadline = models.DateTimeField(
        "Дедлайн проверки кураторами", null=True, blank=True,
        help_text="В это время кураторы перестанут принимать и отклонять отчёты. Пусто — без дедлайна.",
    )

    class Meta:
        verbose_name = "Сроки баллов"
        verbose_name_plural = "Сроки баллов"

    def __str__(self):
        return "Сроки баллов"

    @classmethod
    def get(cls):
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj
