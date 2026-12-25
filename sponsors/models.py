"""
Проект и дедлайн мини-команды, ежедневные отметки по спонсорам.

Сами мини-команды и спонсоры лежат в users (MiniTeam, MiniTeamMembership, SponsorTask).
Здесь отдельные таблицы, потому что у users на сервере нет рабочих миграций.
"""
from datetime import datetime, time, timedelta

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.utils import timezone

from users.models import SponsorTask

REMIND_BEFORE = timedelta(hours=1)
EARLIEST_TIME = time(8)  # чтобы напоминание не пришло ночью


class MiniTeamPlan(models.Model):
    miniteam = models.OneToOneField("users.MiniTeam", on_delete=models.CASCADE, related_name="plan",
                                    verbose_name="Мини-команда")
    project = models.ForeignKey("projects.Project", on_delete=models.SET_NULL, null=True, blank=True,
                                related_name="plans", verbose_name="Проект")
    deadline = models.DateField("Дедлайн", null=True, blank=True,
                                help_text="До этого дня включительно волонтёры отмечаются каждый день")
    deadline_time = models.TimeField("Время дедлайна", default=time(20),
                                     validators=[MinValueValidator(EARLIEST_TIME, "Время дедлайна — не раньше 08:00.")],
                                     help_text="За час до него приходит напоминание")
    deadline_since = models.DateField("Отмечаются с", null=True, editable=False)
    reminded_on = models.DateField("Последнее напоминание", null=True, editable=False)

    class Meta:
        verbose_name = "План мини-команды"
        verbose_name_plural = "Проекты и дедлайны мини-команд"

    def __str__(self):
        return self.miniteam.title

    def save(self, *args, **kwargs):
        # Отметки требуем с дня, когда появился дедлайн. Если прошлый дедлайн уже истёк,
        # новый начинает отсчёт заново: дни между ними пропуском не считаются.
        now = timezone.localtime()
        today = now.date()
        previous, previous_time = (MiniTeamPlan.objects.filter(pk=self.pk).values_list("deadline", "deadline_time")
                                   .first() or (None, None))
        if self.deadline is None:
            self.deadline_since = None
        elif self.deadline_since is None or (previous and previous < today and self.deadline != previous):
            self.deadline_since = today
        if (self.deadline, self.deadline_time) != (previous, previous_time):
            # О новом дедлайне пишем сразу, поэтому сегодня напоминаем, только если до напоминания ещё есть время
            remind_at = (datetime.combine(today, self.deadline_time) - REMIND_BEFORE).time()
            self.reminded_on = today if now.time() >= remind_at else None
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
