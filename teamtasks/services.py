"""Доска для кабинета и уведомления исполнителям."""
from django.utils import timezone

from logs.audit import audited_update
from notifications.services import send
from sponsors.services import person_name
from users.models import Volunteer

from .models import TeamTask


def board_url(team_id):
    """Открывает кабинет сразу на доске этой мини-команды."""
    return f"/cabinet/?tab=miniboard&board={team_id}"


def board(team, access):
    """Задачи мини-команды. Сначала те, у которых ближе срок, без срока в конце, сделанные от новых к старым."""
    lead, member, user_id = access.lead(team), access.member(team), access.user.pk
    tasks = list(team.board_tasks.all())
    active = sorted((t for t in tasks if t.status != TeamTask.Status.DONE),
                    key=lambda t: (t.deadline is None, t.deadline or t.created_at.date(), t.pk))
    done = sorted((t for t in tasks if t.status == TeamTask.Status.DONE), key=lambda t: t.done_at, reverse=True)
    return [{
        "id": t.pk,
        "title": t.title,
        "note": t.note,
        "status": t.status,
        "deadline": t.deadline,
        "done_on": t.done_at and timezone.localdate(t.done_at),
        "assignee": t.assignee_id and {"id": t.assignee_id, "name": person_name(t.assignee)},
        "mine": t.assignee_id == user_id,
        "can_take": member and t.assignee_id is None and t.status != TeamTask.Status.DONE,
        "can_move": lead or t.assignee_id == user_id,
    } for t in active + done]


def notify_assignee(task, by):
    """Пишет исполнителю о новой задаче или новом сроке. Себе самому не пишем."""
    if task.assignee_id is None or task.assignee_id == by.pk or task.status == TeamTask.Status.DONE:
        return
    due = f"Срок: {task.deadline:%d.%m.%Y}. " if task.deadline else ""
    send(Volunteer.objects.filter(pk=task.assignee_id), f"Ваша задача: {task.title}",
         f"{due}Мини-команда «{task.miniteam.title}»", board_url(task.miniteam_id))


def release_tasks(sender, instance, **kwargs):
    """Человека убрали из мини-команды: его несделанные задачи может взять кто-то другой."""
    audited_update(TeamTask.objects.filter(miniteam=instance.miniteam_id, assignee=instance.volunteer_id)
                   .exclude(status=TeamTask.Status.DONE), assignee=None, status=TeamTask.Status.TODO)
