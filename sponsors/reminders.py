"""
Напоминания волонтёрам за час до времени дедлайна.

В обычный день пишем тем, кто сегодня ещё не отметился. В день дедлайна — всем,
у кого остались спонсоры без согласия или отказа. Каждой мини-команде не чаще раза в день.
"""
from collections import defaultdict
from datetime import datetime

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from notifications.services import send
from users.models import Volunteer

from .models import REMIND_BEFORE, MiniTeamPlan
from .services import FINAL, needs_checkin

BASE_URL = "/cabinet/?tab=miniboard"


def _names(sponsors, limit=3):
    names = ", ".join(s.sponsor_name for s in sponsors[:limit])
    return f"{names} и ещё {len(sponsors) - limit}" if len(sponsors) > limit else names


def send_due_reminders():
    """Отправляет напоминания, время которых подошло. Возвращает число получателей."""
    now = timezone.localtime()
    today = now.date()
    plans = MiniTeamPlan.objects.filter(Q(reminded_on=None) | Q(reminded_on__lt=today), deadline__gte=today)
    sent = 0
    for plan in plans.select_related("miniteam"):
        moment = timezone.make_aware(datetime.combine(today, plan.deadline_time))
        if moment - REMIND_BEFORE <= now < moment:
            sent += _remind(plan, today)
    return sent


@transaction.atomic
def _remind(plan, today):
    # Отмечаем до отправки: если проверку запустят дважды, второе напоминание не уйдёт
    fresh = MiniTeamPlan.objects.filter(Q(reminded_on=None) | Q(reminded_on__lt=today), pk=plan.pk)
    if not fresh.update(reminded_on=today):
        return 0
    last_day = plan.deadline == today
    by_volunteer = defaultdict(list)
    for sponsor in plan.miniteam.sponsors.prefetch_related("checkins").order_by("created_at", "pk"):
        if sponsor.assigned_volunteer_id and (sponsor.status not in FINAL if last_day
                                              else needs_checkin(sponsor, plan, today)):
            by_volunteer[sponsor.assigned_volunteer_id].append(sponsor)

    title = "Дедлайн сегодня в" if last_day else "Отметьтесь до"
    text = "Ещё нет согласия или отказа" if last_day else "Сегодня нет отметки"
    return sum(send(Volunteer.objects.filter(pk=pk), f"{title} {plan.deadline_time:%H:%M}: {plan.miniteam.title}",
                    f"{text}: {_names(sponsors)}", BASE_URL)
               for pk, sponsors in by_volunteer.items())
