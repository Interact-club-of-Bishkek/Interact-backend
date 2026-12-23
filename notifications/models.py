from django.conf import settings
from django.db import models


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
