from django.conf import settings
from django.db import models


class Appeal(models.Model):
    """
    Жалоба или идея волонтёра либо куратора. Её видят только автор и администрация клуба.
    Автор хранится и у анонимного обращения (чтобы пришёл ответ), но показывать его нельзя никому.
    """

    KINDS = [("idea", "Идея"), ("complaint", "Жалоба")]
    STATUSES = [
        ("new", "Новое"),
        ("review", "Рассматриваем"),
        ("accepted", "Берём в работу"),
        ("done", "Сделано"),
        ("declined", "Не сейчас"),
    ]

    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="appeals",
                               editable=False, verbose_name="Автор")
    kind = models.CharField("Вид", max_length=10, choices=KINDS)
    title = models.CharField("Коротко", max_length=100)
    text = models.TextField("Подробности", max_length=2000, blank=True)
    is_anonymous = models.BooleanField("Анонимно", default=False)
    status = models.CharField("Статус", max_length=10, choices=STATUSES, default="new")
    reply = models.TextField("Ответ президента", max_length=1000, blank=True)
    created_at = models.DateTimeField("Отправлено", auto_now_add=True)

    class Meta:
        verbose_name = "Обращение"
        verbose_name_plural = "Книга жалоб и идей"
        ordering = ["-created_at", "-pk"]

    def __str__(self):
        return self.title

    @property
    def public_author(self):
        """Имя для показа. У анонимного обращения его нет."""
        return None if self.is_anonymous else self.author.name or self.author.login
