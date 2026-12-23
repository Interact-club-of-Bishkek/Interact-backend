from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import models
from django.db.models import Q
from django.utils import timezone


class Meeting(models.Model):
    """Собрание, которое объявил президент. Участники отвечают «буду» или «не буду» до дедлайна."""

    title = models.CharField("Название", max_length=100)
    place = models.CharField("Место", max_length=200)
    description = models.TextField("Описание", max_length=1000, blank=True)
    starts_at = models.DateTimeField("Начало")
    respond_until = models.DateTimeField("Ответить до")
    direction = models.ForeignKey("directions.VolunteerDirection", on_delete=models.CASCADE, null=True, blank=True,
                                  related_name="meetings", verbose_name="Направление",
                                  help_text="Пусто — собрание для всего клуба")
    is_cancelled = models.BooleanField("Отменено", default=False)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, editable=False,
                                   related_name="+", verbose_name="Кто объявил")
    created_at = models.DateTimeField("Объявлено", auto_now_add=True)

    class Meta:
        verbose_name = "Собрание"
        verbose_name_plural = "Собрания"
        ordering = ["starts_at"]

    def __str__(self):
        return f"{self.title} ({timezone.localtime(self.starts_at):%d.%m.%Y %H:%M})"

    @property
    def is_open(self):
        """Можно ли ещё ответить или поменять ответ."""
        return not self.is_cancelled and timezone.now() < self.respond_until

    def invited(self):
        """Кого ждём. Зарегистрировавшиеся, но не принятые в клуб (без направления и команды), не в счёт."""
        people = get_user_model().objects.filter(is_active=True).exclude(role__in=("president", "admin"))
        if self.direction_id:
            people = people.filter(Q(direction=self.direction_id) | Q(responsible_for_directions=self.direction_id))
        else:
            people = people.filter(
                Q(direction__isnull=False) | Q(volunteer_commands__isnull=False) | ~Q(role="volunteer")
            )
        return people.distinct()


class MeetingResponse(models.Model):
    meeting = models.ForeignKey(Meeting, on_delete=models.CASCADE, related_name="responses", verbose_name="Собрание")
    volunteer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                                  related_name="meeting_responses", verbose_name="Волонтер")
    will_attend = models.BooleanField("Будет")
    reason = models.CharField("Причина отсутствия", max_length=300, blank=True)
    updated_at = models.DateTimeField("Ответил", auto_now=True)

    class Meta:
        verbose_name = "Ответ на собрание"
        verbose_name_plural = "Ответы на собрания"
        constraints = [
            models.UniqueConstraint(fields=["meeting", "volunteer"], name="one_response_per_meeting"),
        ]

    def __str__(self):
        return f"{self.volunteer.name or self.volunteer.login}: {'будет' if self.will_attend else 'не будет'}"
