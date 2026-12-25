from django.conf import settings
from django.db import models


class Idea(models.Model):
    """
    Предложение волонтёра или куратора. Остальные голосуют, президент ставит статус и отвечает.
    Автор хранится и у анонимной идеи (чтобы пришёл ответ), но показывать его нельзя никому.
    """

    STATUSES = [
        ("new", "Новая"),
        ("review", "Рассматриваем"),
        ("accepted", "Берём в работу"),
        ("done", "Сделано"),
        ("declined", "Не сейчас"),
    ]

    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="ideas", editable=False,
                               verbose_name="Автор")
    title = models.CharField("Идея", max_length=100)
    text = models.TextField("Подробности", max_length=2000, blank=True)
    is_anonymous = models.BooleanField("Анонимно", default=False)
    is_private = models.BooleanField("Только президенту", default=False)
    status = models.CharField("Статус", max_length=10, choices=STATUSES, default="new")
    reply = models.TextField("Ответ президента", max_length=1000, blank=True)
    created_at = models.DateTimeField("Предложена", auto_now_add=True)

    class Meta:
        verbose_name = "Идея"
        verbose_name_plural = "Ящик идей"
        ordering = ["-created_at", "-pk"]

    def __str__(self):
        return self.title

    @property
    def public_author(self):
        """Имя для показа. У анонимной идеи его нет."""
        return None if self.is_anonymous else self.author.name or self.author.login


class IdeaVote(models.Model):
    idea = models.ForeignKey(Idea, on_delete=models.CASCADE, related_name="votes")
    volunteer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["idea", "volunteer"], name="one_vote_per_idea")]
