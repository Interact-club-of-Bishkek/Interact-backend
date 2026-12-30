"""Отметки, отчёт по мини-команде и список спонсоров для кабинетов и Excel."""
from datetime import timedelta

from django.utils import timezone

from users.models import SponsorTask

from .roles import roles_of

FINAL = ("agreed", "rejected")
STATUSES = [value for value, _ in SponsorTask.STATUS_CHOICES]


def person_name(person):
    return (person.name or person.login) if person else ""


def track_sponsor(sender, instance, created, raw=False, **kwargs):
    """После каждого сохранения спонсора запоминает день назначения и день вердикта."""
    from .models import SponsorTracking

    if raw:
        return
    today = timezone.localdate()
    tracking = SponsorTracking.objects.filter(sponsor=instance).first()
    if tracking is None:
        tracking = SponsorTracking(sponsor=instance, volunteer_id=instance.assigned_volunteer_id,
                                   assigned_on=timezone.localdate(instance.created_at))
    elif tracking.volunteer_id != instance.assigned_volunteer_id:
        tracking.volunteer_id, tracking.assigned_on = instance.assigned_volunteer_id, today
    if instance.status not in FINAL:
        tracking.closed_on = None
    elif tracking.closed_on is None:
        tracking.closed_on = today
    tracking.save()


def teams_with_data(teams):
    """Мини-команды со всем, что нужно таблице и отчёту, без запросов в цикле."""
    return (teams.select_related("direction", "command", "plan__project", "plan__daily_task", "plan__agreed_task")
            .prefetch_related("memberships__volunteer", "memberships__extra_roles", "sponsors__assigned_volunteer",
                              "sponsors__checkins", "sponsors__tracking", "board_tasks__assignee")
            .order_by("title", "pk"))


def plan_of(team):
    return getattr(team, "plan", None)


def parent_of(team):
    """(ключ, название) направления или команды, к которой относится мини-команда."""
    if team.direction_id:
        return f"direction:{team.direction_id}", team.direction.name
    if team.command_id:
        return f"command:{team.command_id}", team.command.title
    return "", "Без направления"


def needs_checkin(sponsor, plan, today):
    """Ждём ли сегодня отметку: дедлайн поставлен, вердикта нет, волонтёр назначен."""
    return bool(plan and plan.deadline and sponsor.assigned_volunteer_id
                and sponsor.status not in FINAL and all(c.date != today for c in sponsor.checkins.all()))


def missed_days(sponsor, plan, today):
    """
    Дни без отметки. Считаем со следующего дня после назначения (и после появления дедлайна)
    до вчерашнего дня или дня перед вердиктом.
    """
    if not (plan and plan.deadline and sponsor.assigned_volunteer_id):
        return set()
    tracking = getattr(sponsor, "tracking", None)
    start = plan.deadline_since
    assigned = tracking.assigned_on if tracking else timezone.localdate(sponsor.created_at)
    if assigned:
        start = max(start, assigned)
    end = today - timedelta(days=1)
    if sponsor.status in FINAL:
        closed = tracking and tracking.closed_on or timezone.localdate(sponsor.updated_at)
        end = min(end, closed - timedelta(days=1))
    marked = {c.date for c in sponsor.checkins.all()}
    days = (start + timedelta(days=n) for n in range(1, (end - start).days + 1))
    return {day for day in days if day not in marked}


def _counts(sponsors):
    return {"total": len(sponsors), **{s: sum(sp.status == s for sp in sponsors) for s in STATUSES}}


def report(team, today=None):
    """Итоги мини-команды: сколько согласий и отказов, кто не отметился и кто пропускал дни."""
    today = today or timezone.localdate()
    plan = plan_of(team)
    sponsors = list(team.sponsors.all())
    people = {}
    for member in team.memberships.all():
        people[member.volunteer_id] = (person_name(member.volunteer), [], roles_of(member))
    for sponsor in sponsors:
        if sponsor.assigned_volunteer_id:
            people.setdefault(sponsor.assigned_volunteer_id,
                              (person_name(sponsor.assigned_volunteer), [], []))[1].append(sponsor)
    rows = []
    for name, own, roles in people.values():
        if own or "member" in roles:
            missed = set().union(*(missed_days(s, plan, today) for s in own))
            rows.append({"name": name, **_counts(own), "missed_days": len(missed),
                         "waiting_today": sum(needs_checkin(s, plan, today) for s in own)})
    rows.sort(key=lambda row: (-row["agreed"], row["missed_days"], row["name"]))
    return {**_counts(sponsors), "unassigned": sum(not s.assigned_volunteer_id for s in sponsors),
            "waiting_today": sum(row["waiting_today"] for row in rows), "volunteers": rows}
