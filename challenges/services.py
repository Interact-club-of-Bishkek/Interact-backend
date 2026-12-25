"""Прогресс челленджа: сколько принятых отчётов набрал клуб за его дни."""
from datetime import timedelta

from django.db.models import Count, F, Sum
from django.db.models.functions import Greatest
from django.utils import timezone

from notifications.services import club_members, send
from stats.services import approved
from users.models import ActivitySubmission

from .models import Challenge

URL = "/cabinet/"
SHOW_RESULT = timedelta(days=3)  # итог виден ещё немного после последнего дня
TOP_SIZE = 3


def running():
    """Идущий челлендж: срок не вышел и цель ещё не достигнута."""
    return Challenge.objects.filter(ends_on__gte=timezone.localdate(), completed_at=None)


def current():
    """Что показать волонтёрам: последний объявленный, если он идёт или закончился недавно."""
    return Challenge.objects.filter(ends_on__gte=timezone.localdate() - SHOW_RESULT).select_related("task").first()


def announce(challenge):
    send(club_members(), f"Челлендж: {challenge.title}",
         f"Цель: {challenge.goal} до {challenge.ends_on:%d.%m} включительно. {challenge.description}".strip(), URL)


def progress(challenge, person=None):
    filters = {"date__gte": challenge.starts_on, "date__lte": challenge.ends_on}
    if challenge.task_id:
        # У одного отчёта может быть несколько выполнений: «обзвон, 5 раз»
        filters["task"] = challenge.task_id
        amount = Sum(Greatest(F("quantity"), 1))
    else:
        amount = Count("pk")
    reports = approved(**filters).filter(earned__gt=0)
    people = list(reports.values("volunteer", "volunteer__name", "volunteer__login").annotate(amount=amount)
                  .order_by("-amount", "volunteer__name"))
    done = sum(row["amount"] for row in people)
    if done >= challenge.goal and challenge.completed_at is None:
        _complete(challenge)
    return {
        "id": challenge.pk,
        "title": challenge.title,
        "description": challenge.description,
        "task": challenge.task and {"title": challenge.task.title, "title_en": challenge.task.title_en or challenge.task.title},
        "goal": challenge.goal,
        "starts_on": challenge.starts_on.isoformat(),
        "ends_on": challenge.ends_on.isoformat(),
        "days_left": (challenge.ends_on - timezone.localdate()).days,  # 0 — последний день, меньше — закончился
        "is_completed": challenge.completed_at is not None,
        "done": done,
        "pending": ActivitySubmission.objects.filter(status="pending", **filters).count(),
        "people": len(people),
        "mine": next((row["amount"] for row in people if person and row["volunteer"] == person.pk), 0),
        "top": [{"name": row["volunteer__name"] or row["volunteer__login"], "amount": row["amount"]}
                for row in people[:TOP_SIZE]],
    }


def _complete(challenge):
    """
    Отмечаем победу и поздравляем клуб. Проверяется при показе прогресса, планировщик не нужен.
    Условие в update() не даст двум одновременным запросам поздравить дважды.
    """
    challenge.completed_at = timezone.now()
    if Challenge.objects.filter(pk=challenge.pk, completed_at=None).update(completed_at=challenge.completed_at):
        send(club_members(), f"Челлендж выполнен: {challenge.title}", "Цель достигнута. Спасибо каждому, кто помог!", URL)
