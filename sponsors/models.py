"""
Проект и дедлайн мини-команды, ежедневные отметки по спонсорам.

Сами мини-команды и спонсоры лежат в users (MiniTeam, MiniTeamMembership, SponsorTask).
Здесь отдельные таблицы, потому что у users на сервере нет рабочих миграций.
"""
from django.conf import settings
from django.db import models
from django.utils import timezone

from users.models import SponsorTask


class MiniTeamPlan(models.Model):
    miniteam = models.OneToOneField("users.MiniTeam", on_delete=models.CASCADE, related_name="plan",
                                    verbose_name="Мини-команда")
    project = models.ForeignKey("projects.Project", on_delete=models.SET_NULL, null=True, blank=True,
                                related_name="plans", verbose_name="Проект")
    deadline = models.DateField("Дедлайн", null=True, blank=True,
                                help_text="До этого дня включительно волонтёры отмечаются каждый день")
    deadline_since = models.DateField("Отмечаются с", null=True, editable=False)

    class Meta:
        verbose_name = "План мини-команды"
        verbose_name_plural = "Проекты и дедлайны мини-команд"

    def __str__(self):
        return self.miniteam.title

    def save(self, *args, **kwargs):
        # Отметки требуем с дня, когда появился дедлайн. Если прошлый дедлайн уже истёк,
        # новый начинает отсчёт заново: дни между ними пропуском не считаются.
        today = timezone.localdate()
        previous = MiniTeamPlan.objects.filter(pk=self.pk).values_list("deadline", flat=True).first()
        if self.deadline is None:
            self.deadline_since = None
        elif self.deadline_since is None or (previous and previous < today and self.deadline != previous):
            self.deadline_since = today
        super().save(*args, **kwargs)


class SponsorTracking(models.Model):
    """С какого дня спонсор у этого волонтёра и когда по нему вынесли вердикт."""

    sponsor = models.OneToOneField("users.SponsorTask", on_delete=models.CASCADE, related_name="tracking")
    volunteer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    assigned_on = models.DateField(null=True)
    closed_on = models.DateField(null=True)


class SponsorCheckin(models.Model):
    """Отметка за день. Повторная в тот же день заменяет прежнюю."""

    sponsor = models.ForeignKey("users.SponsorTask", on_delete=models.CASCADE, related_name="checkins",
                                verbose_name="Спонсор")
    volunteer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+",
                                  verbose_name="Кто отметил")
    date = models.DateField("День", default=timezone.localdate)
    status = models.CharField("Вердикт", max_length=20, choices=SponsorTask.STATUS_CHOICES)
    comment = models.TextField("Комментарий", blank=True)

    class Meta:
        verbose_name = "Отметка по спонсору"
        verbose_name_plural = "Отметки по спонсорам"
        ordering = ["-date"]
        constraints = [models.UniqueConstraint(fields=["sponsor", "date"], name="one_checkin_per_day")]

    def __str__(self):
        return f"{self.sponsor.sponsor_name}: {self.get_status_display()} ({self.date:%d.%m.%Y})"
