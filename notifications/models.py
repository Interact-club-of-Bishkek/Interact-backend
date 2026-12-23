from django.conf import settings
from django.db import models


class Notification(models.Model):
    """Уведомление во вкладке «Уведомления». Хранится, даже если на телефоне push не включён."""

    volunteer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                                  related_name="notifications", verbose_name="Волонтер")
    title = models.CharField("Заголовок", max_length=300)
    text = models.CharField("Текст", max_length=600, blank=True)
    url = models.CharField("Страница", max_length=300, blank=True)
    is_read = models.BooleanField("Прочитано", default=False)
    created_at = models.DateTimeField("Когда", auto_now_add=True, db_index=True)

    class Meta:
        verbose_name = "Уведомление"
        verbose_name_plural = "Уведомления"
        ordering = ["-pk"]

    def __str__(self):
        return self.title


class PushSubscription(models.Model):
    """Телефон или браузер, на котором человек включил уведомления."""

    volunteer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                                  related_name="push_subscriptions", verbose_name="Волонтер")
    endpoint = models.CharField("Адрес устройства", max_length=1000, unique=True)
    p256dh = models.CharField(max_length=200)
    auth = models.CharField(max_length=100)
    created_at = models.DateTimeField("Подключено", auto_now_add=True)

    class Meta:
        verbose_name = "Устройство с уведомлениями"
        verbose_name_plural = "Устройства с уведомлениями"

    def __str__(self):
        return f"{self.volunteer} ({self.created_at:%d.%m.%Y})"
