from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models


class Challenge(models.Model):
    """Общая цель клуба на несколько дней. Прогресс не хранится, его считает services.progress()."""

    title = models.CharField("Название", max_length=100)
    description = models.TextField("Описание", max_length=500, blank=True)
    task = models.ForeignKey("users.ActivityTask", on_delete=models.CASCADE, null=True, blank=True, related_name="+",
                             verbose_name="Задание", help_text="Пусто — считается любой принятый отчёт")
    goal = models.PositiveIntegerField("Цель", validators=[MinValueValidator(1), MaxValueValidator(100000)])
    starts_on = models.DateField("Первый день")
    ends_on = models.DateField("Последний день")
    completed_at = models.DateTimeField("Цель достигнута", null=True, blank=True, editable=False)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, editable=False,
                                   related_name="+", verbose_name="Кто объявил")

    class Meta:
        verbose_name = "Челлендж"
        verbose_name_plural = "Челленджи"
        ordering = ["-starts_on", "-pk"]

    def __str__(self):
        return self.title
