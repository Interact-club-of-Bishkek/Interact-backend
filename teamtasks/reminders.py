"""Напоминание о задаче мини-команды: накануне срока в 10:00, один раз на каждый срок."""
from datetime import time, timedelta

from django.db.models import F, Q
from django.utils import timezone

from notifications.services import send
from users.models import Volunteer

from .models import TeamTask
from .services import board_url

REMIND_FROM = time(10)
REMIND_UNTIL = time(21)  # задачу могли добавить поздно вечером, ночью не пишем


def send_task_reminders():
    """Отправляет напоминания, время которых подошло. Возвращает число получателей."""
    now = timezone.localtime()
    if not REMIND_FROM <= now.time() < REMIND_UNTIL:
        return 0
    today = now.date()
    due = (TeamTask.objects.filter(deadline__in=(today, today + timedelta(days=1)), assignee__isnull=False)
           .exclude(status=TeamTask.Status.DONE)
           .filter(Q(reminded_for=None) | ~Q(reminded_for=F("deadline"))))
    sent = 0
    for task in due.select_related("miniteam"):
        # Отмечаем до отправки: если проверку запустят дважды, второе напоминание не уйдёт
        if due.filter(pk=task.pk).update(reminded_for=task.deadline):
            when = "сегодня" if task.deadline == today else "завтра"
            sent += send(Volunteer.objects.filter(pk=task.assignee_id), f"Срок {when}: {task.title}",
                         f"Мини-команда «{task.miniteam.title}»", board_url(task.miniteam_id))
    return sent
