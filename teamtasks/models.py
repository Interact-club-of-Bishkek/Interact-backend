"""
Доска задач мини-команды: «Сделать», «В работе», «Готово».

Это обычные дела команды («напечатать афиши»). Со спонсорами (users.SponsorTask)
и заданиями клуба за баллы (users.ActivityTask) они не связаны.
"""
from django.conf import settings
from django.db import models
from django.utils import timezone


class TeamTask(models.Model):
    class Status(models.TextChoices):
        TODO = "todo", "Сделать"
        DOING = "doing", "В работе"
        DONE = "done", "Готово"

    miniteam = models.ForeignKey("users.MiniTeam", on_delete=models.CASCADE, related_name="board_tasks",
                                 verbose_name="Мини-команда")
    title = models.CharField("Что сделать", max_length=200)
    note = models.TextField("Подробности", max_length=1000, blank=True)
    status = models.CharField("Статус", max_length=10, choices=Status.choices, default=Status.TODO)
    deadline = models.DateField("Срок", null=True, blank=True)
    assignee = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                 related_name="board_tasks", verbose_name="Кто делает",
                                 help_text="Пусто: задачу может взять любой участник")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, editable=False,
                                   related_name="+", verbose_name="Кто добавил")
    created_at = models.DateTimeField("Добавлена", auto_now_add=True)
    done_at = models.DateTimeField("Когда сделана", null=True, editable=False)
    reminded_for = models.DateField("О каком сроке напомнили", null=True, editable=False)

    class Meta:
        verbose_name = "Задача мини-команды"
        verbose_name_plural = "Задачи мини-команд"
        ordering = ["pk"]

    def __str__(self):
        return self.title

    def save(self, *args, **kwargs):
        if self.status != self.Status.DONE:
            self.done_at = None
        elif self.done_at is None:
            self.done_at = timezone.now()
        super().save(*args, **kwargs)
