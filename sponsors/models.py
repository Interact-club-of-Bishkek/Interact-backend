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

from users.models import MiniTeamMembership, SponsorTask

REMIND_BEFORE = timedelta(hours=1)
EARLIEST_TIME = time(8)  # чтобы напоминание не пришло ночью


class MiniTeamPlan(models.Model):
    miniteam = models.OneToOneField("users.MiniTeam", on_delete=models.CASCADE, related_name="plan",
                                    verbose_name="Мини-команда")
    project = models.ForeignKey("projects.Project", on_delete=models.SET_NULL, null=True, blank=True,
                                related_name="plans", verbose_name="Проект")
    deadline = models.TimeField("Дедлайн каждый день", null=True, blank=True,
                                validators=[MinValueValidator(EARLIEST_TIME, "Время дедлайна — не раньше 08:00.")],
                                help_text="До этого времени волонтёры отмечаются каждый день, пока нет согласия "
                                          "или отказа. За час приходит напоминание")
    daily_task = models.ForeignKey("users.ActivityTask", on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name="+", verbose_name="Задание за обновление",
                                   help_text="За каждую отметку по спонсору волонтёр получает заявку на баллы")
    agreed_task = models.ForeignKey("users.ActivityTask", on_delete=models.SET_NULL, null=True, blank=True,
                                    related_name="+", verbose_name="Задание за согласие")
    deadline_since = models.DateField("Отмечаются с", null=True, editable=False)
    reminded_on = models.DateField("Последнее напоминание", null=True, editable=False)

    class Meta:
        verbose_name = "План мини-команды"
        verbose_name_plural = "Проекты и дедлайны мини-команд"

    def __str__(self):
        return self.miniteam.title

    def save(self, *args, **kwargs):
        now = timezone.localtime()
        previous = MiniTeamPlan.objects.filter(pk=self.pk).values_list("deadline", flat=True).first()
        if self.deadline is None:
            self.deadline_since = None
        elif self.deadline_since is None:
            self.deadline_since = now.date()  # раньше отметок не требовали, пропусков за те дни нет
        if self.deadline and self.deadline != previous:
            # О новом дедлайне пишем сразу, поэтому сегодня напоминаем, только если до напоминания ещё есть время
            remind_at = (datetime.combine(now, self.deadline) - REMIND_BEFORE).time()
            self.reminded_on = now.date() if now.time() >= remind_at else None
        super().save(*args, **kwargs)
        if self.project_id:
            ProjectOwner.remember(self.project_id, self.miniteam)


class ProjectOwner(models.Model):
    """Чей проект: направления или команды. Остаётся, когда мини-команду удалили, чтобы кураторы видели проект."""

    project = models.ForeignKey("projects.Project", on_delete=models.CASCADE, related_name="owners",
                                verbose_name="Проект")
    direction = models.ForeignKey("directions.VolunteerDirection", on_delete=models.CASCADE, null=True, blank=True,
                                  related_name="+", verbose_name="Направление")
    command = models.ForeignKey("commands.Command", on_delete=models.CASCADE, null=True, blank=True,
                                related_name="+", verbose_name="Команда")

    class Meta:
        verbose_name = "Чей проект"
        verbose_name_plural = "Чьи проекты"

    def __str__(self):
        return f"{self.project}: {self.direction or self.command}"

    @classmethod
    def remember(cls, project_id, team):
        owner = {"project_id": project_id, "direction_id": team.direction_id, "command_id": team.command_id}
        if (team.direction_id or team.command_id) and not cls.objects.filter(**owner).exists():
            cls.objects.create(**owner)


class ExtraRole(models.Model):
    """Вторая и третья должность участника мини-команды. Главная лежит в MiniTeamMembership.role."""

    membership = models.ForeignKey("users.MiniTeamMembership", on_delete=models.CASCADE, related_name="extra_roles",
                                   verbose_name="Участник")
    role = models.CharField("Должность", max_length=20, choices=MiniTeamMembership.ROLE_CHOICES)

    class Meta:
        verbose_name = "Дополнительная должность"
        verbose_name_plural = "Дополнительные должности"
        constraints = [models.UniqueConstraint(fields=["membership", "role"], name="one_extra_role_per_member")]

    def __str__(self):
        return f"{self.membership}: {self.get_role_display()}"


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
    submission = models.ForeignKey("users.ActivitySubmission", on_delete=models.SET_NULL, null=True, editable=False,
                                   related_name="sponsor_checkins", verbose_name="Заявка на баллы")
    agreed_submission = models.ForeignKey("users.ActivitySubmission", on_delete=models.SET_NULL, null=True,
                                          editable=False, related_name="+", verbose_name="Заявка за согласие")

    class Meta:
        verbose_name = "Отметка по спонсору"
        verbose_name_plural = "Отметки по спонсорам"
        ordering = ["-date"]
        constraints = [models.UniqueConstraint(fields=["sponsor", "date"], name="one_checkin_per_day")]

    def __str__(self):
        return f"{self.sponsor.sponsor_name}: {self.get_status_display()} ({self.date:%d.%m.%Y})"
