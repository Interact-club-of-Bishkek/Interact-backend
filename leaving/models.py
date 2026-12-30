from django.conf import settings
from django.db import models
from django.db.models import Q


class LeavingForm(models.Model):
    """
    Анкета ухода: почему человек уходит из клуба. Сама анкета ничего не отключает.
    Пока президент не решил (status=new), её можно забрать. Решение «ушёл» отключает вход на сайт.
    """

    REASONS = [
        ("time", "Не хватает времени, учёба"),
        ("work", "Работа"),
        ("moving", "Переезд"),
        ("interest", "Стало неинтересно"),
        ("people", "Отношения в команде"),
        ("other", "Другое"),
    ]
    STATUSES = [("new", "Ждёт решения"), ("left", "Ушёл"), ("stayed", "Остался")]

    volunteer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="leaving_forms",
                                  verbose_name="Волонтёр")
    reason = models.CharField("Причина", max_length=10, choices=REASONS)
    text = models.TextField("Своими словами", max_length=1000)
    status = models.CharField("Решение", max_length=10, choices=STATUSES, default="new")
    created_at = models.DateTimeField("Отправлена", auto_now_add=True)
    closed_at = models.DateTimeField("Когда решено", null=True, blank=True)

    class Meta:
        verbose_name = "Анкета ухода"
        verbose_name_plural = "Анкеты ухода"
        ordering = ["-created_at", "-pk"]
        constraints = [models.UniqueConstraint(fields=["volunteer"], condition=Q(status="new"),
                                               name="one_open_leaving_form")]

    def __str__(self):
        return f"{self.volunteer}: {self.get_reason_display()}"
