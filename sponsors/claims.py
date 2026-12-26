"""
Баллы за спонсоров: отметка волонтёра сама попадает в заявку на баллы.

Задания выбирает мини-куратор: одно за каждодневное обновление, другое за согласие.
Не выбрано — заявки нет. Чтобы у куратора не копилась куча заявок, отметки волонтёра
за неделю складываются в одну заявку на задание, пока её не проверили: количество — это
число отметок, в комментарии спонсоры и вердикты. После проверки начинается новая заявка.
Неделя, а не дольше, потому что по дате заявки считается серия «недель подряд» (stats/services.py).
"""
import re
from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal

from django.db.models import Exists, OuterRef, Q
from django.utils import timezone

from points_window.services import apply_deadlines
from users.models import ActivitySubmission, ActivityTask, AppSettings, Volunteer

from .models import SponsorCheckin
from .services import FINAL, plan_of

# Поле отметки с заявкой: поле плана с заданием
CLAIMS = {"submission": "daily_task", "agreed_submission": "agreed_task"}


def points_for(task, marks):
    """
    Баллы за отметки. Если в названии задания есть число («Обзвон более 3 спонсоров»),
    его баллы даются за столько отметок, а одна отметка стоит долю от них.
    """
    number = re.search(r"\b\d{1,2}\b", task.title)  # годы и другие большие числа не в счёт
    per = max(int(number.group()), 1) if number else 1
    return (Decimal(task.points) * marks / per).quantize(Decimal("0.1"), ROUND_HALF_UP)


def _is_open():
    app_settings, _ = apply_deadlines(AppSettings.get_settings())
    return app_settings.is_points_submission_open


def allowed_tasks(team):
    """Из чего выбирает мини-куратор: общие задания, задания команды и команд направления. Без штрафов и корректировок."""
    own = Q(command=None)
    if team.command_id:
        own |= Q(command=team.command_id)
    if team.direction_id:
        own |= Q(command__direction=team.direction_id)
    tasks = ActivityTask.objects.filter(own).select_related("command").order_by("order", "title")
    return [task for task in tasks if not re.search("штраф|корректировка", task.title.lower())]


def task_data(task):
    return task and {"id": task.pk, "title": task.title, "per_mark": points_for(task, 1)}


def _open_claim(field, task, volunteer, team, today):
    """Непроверенная заявка этой недели, которую видит тот же куратор, или новая."""
    # Блокируем волонтёра, чтобы две отметки сразу не создали две заявки
    Volunteer.objects.select_for_update().get(pk=volunteer.pk)
    direction = team.command.direction if team.command_id else team.direction
    target = {"volunteer": volunteer, "task": task, "command": team.command, "direction": direction}
    monday = today - timedelta(days=today.weekday())
    claim = (ActivitySubmission.objects.select_for_update(of=("self",))
             # Отчёт, который волонтёр написал сам, не трогаем
             .filter(Exists(SponsorCheckin.objects.filter(**{field: OuterRef("pk")})),
                     **target, status="pending", date__gte=monday).first())
    return claim or ActivitySubmission(**target, quantity=0)


def _describe(checkins):
    """По строке на спонсора: последний вердикт и дни, когда волонтёр отметился."""
    by_sponsor = {}
    for checkin in checkins:
        by_sponsor.setdefault(checkin.sponsor_id, []).append(checkin)
    lines = []
    for marks in by_sponsor.values():
        last = marks[-1]
        comment = f" {' '.join(last.comment.split()).rstrip('.')}." if last.comment else ""
        lines.append(f"• {last.sponsor.sponsor_name} ({last.sponsor.miniteam.title}): {last.get_status_display()}."
                     f"{comment} Отметки: {', '.join(f'{c.date:%d.%m}' for c in marks)}")
    return "\n".join(lines)


def _refresh(field, claim, today):
    checkins = list(SponsorCheckin.objects.filter(**{field: claim}).select_related("sponsor__miniteam")
                    .order_by("date", "pk"))
    if not checkins:
        claim.delete()
        return
    claim.quantity = len(checkins)
    claim.points_awarded = points_for(claim.task, len(checkins))
    claim.description = _describe(checkins)
    claim.date = today
    claim.save()


def _link(checkin, field, claim):
    setattr(checkin, field, claim)
    checkin.save(update_fields=[field])


def claim_points(checkin, previous_status, user):
    """Добавляет отметку в заявки на баллы. Вызывать в транзакции."""
    sponsor, today = checkin.sponsor, timezone.localdate()
    plan = plan_of(sponsor.miniteam)
    counts = {
        # «Ожидает внимания» значит, что спонсору ещё не звонили. После вердикта обновлений уже нет, только исправления
        "submission": checkin.status != "pending",
        "agreed_submission": checkin.status == "agreed",
    }
    new = {
        "submission": previous_status not in FINAL,
        # За одно согласие платим один раз, даже если вердикт потом меняли
        "agreed_submission": previous_status != "agreed"
                             and not sponsor.checkins.filter(agreed_submission__isnull=False).exists(),
    }
    for field, task_field in CLAIMS.items():
        claim_id = getattr(checkin, f"{field}_id")
        if claim_id:
            # Отметку за сегодня поправили: меняем заявку, если её ещё не проверили
            claim = (ActivitySubmission.objects.select_for_update(of=("self",))
                     .filter(pk=claim_id, status="pending").first())
            if claim:
                if not counts[field]:
                    _link(checkin, field, None)
                _refresh(field, claim, today)
            continue
        task = getattr(plan, task_field, None)
        if not (task and counts[field] and new[field] and sponsor.assigned_volunteer_id == user.pk and _is_open()):
            continue
        claim = _open_claim(field, task, user, sponsor.miniteam, today)
        if claim.pk is None:
            claim.save()
        _link(checkin, field, claim)
        _refresh(field, claim, today)
