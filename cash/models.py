import uuid
from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.utils import timezone


def receipt_path(instance, filename):
    return f"receipts/{uuid.uuid4().hex}.jpg"


class CashEntry(models.Model):
    """Одна запись в кассе проекта: её вносит куратор или президент. Итоги не хранятся, их считает services.totals()."""

    INCOME, EXPENSE = "income", "expense"
    KINDS = [(INCOME, "Доход"), (EXPENSE, "Расход")]

    # PROTECT: вместе с проектом нельзя случайно стереть его деньги
    project = models.ForeignKey("projects.Project", on_delete=models.PROTECT, related_name="cash_entries",
                                verbose_name="Проект")
    kind = models.CharField("Доход или расход", max_length=10, choices=KINDS)
    amount = models.DecimalField("Сумма, сом", max_digits=10, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))])
    title = models.CharField("От кого или на что", max_length=200)
    date = models.DateField("Дата", default=timezone.localdate)
    receipt = models.FileField("Фото чека", upload_to=receipt_path, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, editable=False,
                                   related_name="+", verbose_name="Кто записал")
    created_at = models.DateTimeField("Когда записано", auto_now_add=True)

    class Meta:
        verbose_name = "Запись кассы"
        verbose_name_plural = "Касса проектов"
        ordering = ["-date", "-pk"]

    def __str__(self):
        return f"{self.get_kind_display()} {self.amount} сом: {self.title}"
