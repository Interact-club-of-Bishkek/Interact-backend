"""
Баллы за обзвон: отметка волонтёра сама попадает в заявку на баллы.

Чтобы у куратора не копилась куча заявок, все отметки волонтёра за неделю складываются в одну,
пока её не проверили: количество — это число отметок, в комментарии спонсоры и вердикты.
После проверки следующие отметки идут в новую заявку. Неделя, а не дольше, потому что
по дате заявки считается серия «недель подряд» (stats/services.py).
"""
import re
from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal

from django.db.models import Exists, OuterRef
from django.utils import timezone

from points_window.services import apply_deadlines
from users.models import ActivitySubmission, ActivityTask, AppSettings, Volunteer

from .models import SponsorCheckin

TASK_TITLE = "Обзвон спонсоров"


def points_for(task, marks):
    """
    Баллы за отметки. Если в названии задания есть число («Обзвон более 3 спонсоров»),
    его баллы даются за столько отметок, а одна отметка стоит долю от них.
    """
    number = re.search(r"\d+", task.title)
    per = max(int(number.group()), 1) if number else 1
    return (Decimal(task.points) * marks / per).quantize(Decimal("0.1"), ROUND_HALF_UP)


def _is_open():
    app_settings, _ = apply_deadlines(AppSettings.get_settings())
    return app_settings.is_points_submission_open


def _is_calls(title):
    title = title.lower()
    return "обзвон" in title and "спонсор" in title


def calls_task(command_id=None):
    """
    Задание клуба про обзвон спонсоров («Обзвон спонсора» и похожие) из справочника: баллы за отметку берутся из него.
    Сначала задание этой команды, потом общее, потом любое. Если нет никакого, создаём.
    """
    found = [task for task in ActivityTask.objects.all() if _is_calls(task.title)]
    if found:
        return min(found, key=lambda task: 0 if command_id and task.command_id == command_id
                   else 1 if task.command_id is None else 2)
    return ActivityTask.objects.create(title=TASK_TITLE, title_en="Sponsor calls", points=1, is_flexible=True)


def _open_claim(volunteer, team, today):
    """Непроверенная заявка этой недели, которую видит тот же куратор, или новая."""
    # Блокируем волонтёра, чтобы две отметки сразу не создали две заявки
    Volunteer.objects.select_for_update().get(pk=volunteer.pk)
    task = calls_task(team.command_id)
    direction = team.command.direction if team.command_id else team.direction
    target = {"volunteer": volunteer, "task": task, "command": team.command, "direction": direction}
    monday = today - timedelta(days=today.weekday())
    claim = (ActivitySubmission.objects.select_for_update(of=("self",))
             # Отчёт, который волонтёр написал сам, не трогаем
             .filter(Exists(SponsorCheckin.objects.filter(submission=OuterRef("pk"))),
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


def _refresh(claim, today):
    checkins = list(claim.sponsor_checkins.select_related("sponsor__miniteam").order_by("date", "pk"))
    if not checkins:
        claim.delete()
        return
    claim.quantity = len(checkins)
    claim.points_awarded = points_for(claim.task, len(checkins))
    claim.description = _describe(checkins)
    claim.date = today
    claim.save()


def claim_points(checkin, user):
    """Добавляет отметку в заявку на баллы. Вызывать в транзакции."""
    sponsor, today = checkin.sponsor, timezone.localdate()
    if checkin.submission_id:
        # Отметку за сегодня поправили: меняем заявку, если её ещё не проверили
        claim = (ActivitySubmission.objects.select_for_update(of=("self",))
                 .filter(pk=checkin.submission_id, status="pending").first())
        if claim is None:
            return
        if checkin.status == "pending":
            checkin.submission = None
            checkin.save(update_fields=["submission"])
        _refresh(claim, today)
        return
    # «Ожидает внимания» значит, что спонсору ещё не звонили
    if checkin.status == "pending" or sponsor.assigned_volunteer_id != user.pk or not _is_open():
        return
    claim = _open_claim(user, sponsor.miniteam, today)
    if claim.pk is None:
        claim.save()
    checkin.submission = claim
    checkin.save(update_fields=["submission"])
    _refresh(claim, today)
