import json

from django.contrib.auth import get_user_model
from django.db import models

User = get_user_model()


class ActionLog(models.Model):
    ACTION_CHOICES = [
        ("create", "Создание"),
        ("update", "Изменение"),
        ("delete", "Удаление"),
    ]
    SOURCE_CHOICES = [
        ("admin", "Админка"),
        ("site", "Сайт"),
    ]

    user = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, verbose_name="Пользователь")
    user_repr = models.CharField("Кто (как был записан)", max_length=255, blank=True, default="")
    action = models.CharField(max_length=255, choices=ACTION_CHOICES, verbose_name="Действие")
    model_name = models.CharField(max_length=255, verbose_name="Модель")
    model_label = models.CharField("Модель (код)", max_length=100, blank=True, default="", db_index=True)
    object_id = models.PositiveIntegerField(null=True, verbose_name="ID объекта")
    object_repr = models.CharField("Объект", max_length=255, blank=True, default="")
    source = models.CharField("Где", max_length=20, choices=SOURCE_CHOICES, blank=True, default="")
    path = models.CharField("Адрес запроса", max_length=255, blank=True, default="")
    changes = models.TextField(null=True, blank=True, verbose_name="Изменения")
    timestamp = models.DateTimeField(auto_now_add=True, verbose_name="Время", db_index=True)

    class Meta:
        ordering = ['-timestamp']
        verbose_name = "Лог действия"
        verbose_name_plural = "Логи действий"

    def __str__(self):
        return f"{self.timestamp} — {self.user_repr or self.user} — {self.action}"

    def get_changes(self):
        try:
            data = json.loads(self.changes or "{}")
            return data if isinstance(data, dict) else {}
        except ValueError:
            return {}
