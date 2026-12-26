"""
Статистика по волонтёрам: сводка и карточка для президента, личные итоги года.

Своих таблиц нет, всё считается по отчётам (ActivitySubmission), журналу посещаемости
(Attendance) и собраниям. Баллы считаются так же, как в recalc_volunteer_points.
"""
from collections import Counter
from datetime import date, timedelta
from decimal import Decimal

from django.db.models import Count, DecimalField, F, Q, Sum, Value
from django.db.models.functions import Coalesce, NullIf, TruncMonth
from django.utils import timezone

from directions.models import VolunteerDirection
from notifications.services import club_members
from projects.models import Project
from sponsors.roles import roles_display
from users.models import ActivitySubmission, AppSettings, Attendance

PERIODS = ("30", "year", "all")
TOP_SIZE = 20
RECENT_REPORTS = 10

_DECIMAL = DecimalField(max_digits=12, decimal_places=1)
POINTS = Coalesce(
    F("points_awarded"), F("task__points") * Coalesce(NullIf(F("quantity"), 0), Value(1)), output_field=_DECIMAL)

REPORTS = Count("pk", filter=Q(earned__gte=0))  # списание баллов — тоже запись, но не отчёт


def approved(**filters):
    return ActivitySubmission.objects.filter(status="approved", **filters).annotate(earned=POINTS)


def _total(submissions):
    return submissions.aggregate(total=Sum("earned"))["total"] or Decimal(0)


def _by_month(submissions, months):
    """Баллы по месяцам. months — первые числа месяцев, пустые месяцы остаются нулями."""
    rows = (submissions.filter(date__gte=months[0]).annotate(month=TruncMonth("date"))
            .values("month").annotate(total=Sum("earned")).values_list("month", "total"))
    totals = dict(rows)
    return [{"month": month.isoformat(), "points": float(totals.get(month, 0))} for month in months]


def _last_months(count=12):
    today = timezone.localdate()
    last = today.year * 12 + today.month - 1
    return [date(n // 12, n % 12 + 1, 1) for n in range(last - count + 1, last + 1)]


def _attendance(records):
    """Доля посещений. Уважительные пропуски в расчёт не входят. None, если отметок нет."""
    counts = Counter(records)
    came = counts["present"] + counts["late"]
    total = came + counts["absent"]
    return {"came": came, "late": counts["late"], "absent": counts["absent"], "excused": counts["excused"],
            "percent": round(came * 100 / total) if total else None}


def _directions(person):
    """Направления человека. Куратор считается участником того, за которое отвечает."""
    return {d.pk: d.name for d in (*person.direction.all(), *person.responsible_for_directions.all())}


def _photo(person):
    return person.image.url if person.image else ""


# ---------- серия активности ----------

STREAK_WEEKS = 8  # сколько последних недель показываем
WEEK = timedelta(days=7)


def _monday(day):
    return day - timedelta(days=day.weekday())


def _run(active, week):
    """Длина серии, которая заканчивается неделей week. Одну пропущенную неделю подряд прощаем, две — конец."""
    length = missed = 0
    while missed < 2:
        if week in active:
            length, missed = length + 1, 0
        else:
            missed += 1
        week -= WEEK
    return length


def streak(person):
    """
    Недели подряд с добрым делом. Неделя засчитана, если есть отчёт (принятый или ещё на проверке)
    или отметка о присутствии. Считается по датам, поэтому поздняя проверка отчёта серию не обрывает.
    """
    today = timezone.localdate()
    reports = person.submissions.annotate(earned=POINTS).filter(Q(status="approved", earned__gt=0) | Q(status="pending"))
    visits = person.attendance_records.filter(status__in=("present", "late"))
    days = [*reports.filter(date__lte=today).values_list("date", flat=True),
            *visits.filter(date__lte=today).values_list("date", flat=True)]
    active = {_monday(day) for day in days}
    this_week = _monday(today)
    done = this_week in active
    # Текущая неделя ещё не кончилась, поэтому пропуском не считается
    length = _run(active, this_week if done else this_week - WEEK)
    return {
        "weeks": length,
        "best": max((_run(active, week) for week in active), default=0),
        "done": done,
        "last_chance": bool(length) and not done and this_week - WEEK not in active,
        "recent": [this_week - WEEK * back in active for back in range(STREAK_WEEKS - 1, -1, -1)],
        "is_submission_open": AppSettings.get_settings().is_points_submission_open,
    }


# ---------- президент ----------

def overview(period, direction=None):
    today = timezone.localdate()
    since = {"30": today - timedelta(days=29), "year": date(today.year, 1, 1), "all": None}[period]
    dates = {"date__gte": since, "date__lte": today} if since else {}

    people = {p.pk: p for p in club_members(direction and direction.pk).prefetch_related("direction", "responsible_for_directions")}
    belongs = {pk: _directions(p) for pk, p in people.items()}
    earned = {
        row["volunteer"]: row for row in
        approved(volunteer__in=people, **dates).values("volunteer").annotate(points=Sum("earned"), reports=REPORTS)
    }

    def points(pk):
        return earned[pk]["points"] if pk in earned else Decimal(0)

    marks = {}
    attendance = Attendance.objects.filter(volunteer__in=people, **dates)
    if direction:
        attendance = attendance.filter(direction=direction)
    for direction_id, status in attendance.values_list("direction", "status"):
        marks.setdefault(direction_id, []).append(status)

    groups = []
    for group in VolunteerDirection.objects.filter(**({"pk": direction.pk} if direction else {})):
        members = [pk for pk in people if group.pk in belongs[pk]]
        if members:
            groups.append({
                "id": group.pk,
                "name": group.name,
                "volunteers": len(members),
                "active": sum(pk in earned and earned[pk]["reports"] > 0 for pk in members),
                "points": float(sum(points(pk) for pk in members)),
                "attendance": _attendance(marks.get(group.pk, []))["percent"],
            })

    top = sorted((pk for pk in earned if points(pk) > 0), key=lambda pk: (-points(pk), people[pk].name or ""))
    return {
        "totals": {
            "volunteers": len(people),
            "active": sum(row["reports"] > 0 for row in earned.values()),
            "points": float(sum(row["points"] for row in earned.values())),
            "reports": sum(row["reports"] for row in earned.values()),
            "attendance": _attendance([s for group in marks.values() for s in group])["percent"],
        },
        "months": _by_month(approved(volunteer__in=people), _last_months()),
        "directions": sorted(groups, key=lambda g: (-g["points"], g["name"])),
        "top": [{
            "id": pk,
            "name": people[pk].name or people[pk].login,
            "photo": _photo(people[pk]),
            "directions": list(belongs[pk].values()),
            "points": float(points(pk)),
            "reports": earned[pk]["reports"],
        } for pk in top[:TOP_SIZE]],
        "all_directions": list(VolunteerDirection.objects.order_by("name").values("id", "name")),
    }


def volunteer_card(person):
    reports = approved(volunteer=person)
    members = club_members()
    rank = None
    if person.point > 0 and members.filter(pk=person.pk).exists():
        rank = members.filter(point__gt=person.point).count() + 1
    return {
        "id": person.pk,
        "name": person.name or person.login,
        "photo": _photo(person),
        "role": person.get_role_display(),
        "is_active": person.is_active,
        "points": float(person.point),
        "rank": rank,
        "reports": reports.aggregate(count=REPORTS)["count"],
        "streak": streak(person)["weeks"],
        "yellow_cards": person.yellow_cards.count(),
        "directions": [d.name for d in person.direction.all()],
        "curates": [d.name for d in person.responsible_for_directions.all()],
        "commands": [c.title for c in person.volunteer_commands.all()],
        "leads": [c.title for c in person.led_commands.all()],
        "mini_teams": [{"title": m.miniteam.title, "role": roles_display(m)}
                       for m in person.miniteam_roles.select_related("miniteam").prefetch_related("extra_roles")],
        "attendance": _attendance(person.attendance_records.values_list("status", flat=True)),
        "months": _by_month(reports, _last_months()),
        "recent": [{
            "title": r.task.title,
            "date": r.date.isoformat(),
            "points": float(r.earned),
            "text": r.description or "",
        } for r in reports.select_related("task").order_by("-date", "-pk")[:RECENT_REPORTS]],
    }


# ---------- итоги года ----------

def recap_year():
    """В январе показываем прошедший год, в остальное время — текущий."""
    today = timezone.localdate()
    return today.year - 1 if today.month == 1 else today.year


def _persona(reports, tasks, months, attendance):
    """Шуточное звание по тому, что у человека получалось лучше всего."""
    if attendance["came"] >= 10 and attendance["percent"] >= 90:
        return "always"
    if reports >= 30:
        return "engine"
    if sum(m["points"] > 0 for m in months) >= 8:
        return "evergreen"
    if len(tasks) >= 6:
        return "master"
    if reports >= 5 and tasks[0]["count"] >= reports * 0.6:
        return "guru"
    total = sum(m["points"] for m in months)
    if reports >= 4 and total > 0 and max(m["points"] for m in months) > total / 2:
        return "sprinter"
    return "heart"


def _groups(person):
    """Все группы человека. Ключ с типом: у направления и команды номера могут совпасть."""
    return {**{("direction", pk): name for pk, name in _directions(person).items()},
            **{("command", c.pk): c.title for c in person.volunteer_commands.all()}}


def _soulmate(person, points, totals):
    """
    Самый похожий человек в клубе: баллы за год и общие команды весят поровну.
    totals — баллы за год по людям. None, если похожих нет.
    """
    if points <= 0:
        return None
    mine = _groups(person)
    best = None
    others = club_members().filter(pk__in=totals).exclude(pk=person.pk).order_by("pk")
    for other in others.prefetch_related("direction", "responsible_for_directions", "volunteer_commands"):
        theirs = _groups(other)
        shared = mine.keys() & theirs.keys()
        closeness = float(min(points, totals[other.pk]) / max(points, totals[other.pk]))
        if not shared and closeness < 0.8:
            continue
        score = closeness + len(shared) / len(mine.keys() | theirs.keys()) if shared else closeness
        if best is None or score > best[0]:
            best = (score, other, [name for key, name in mine.items() if key in shared])
    if best is None:
        return None
    _, other, shared = best
    return {"name": other.name or other.login, "photo": _photo(other), "points": float(totals[other.pk]), "shared": shared}


def my_year(person):
    year = recap_year()
    club = approved(date__year=year)
    mine = club.filter(volunteer=person)
    good = mine.filter(earned__gt=0)  # штрафы — не достижения: в счёт баллов входят, в отчёты и задания нет
    months = _by_month(mine.filter(date__year=year), [date(year, m, 1) for m in range(1, 13)])
    tasks = list(good.order_by().values("task__title", "task__title_en").annotate(count=Count("pk"))
                 .order_by("-count", "task__title"))
    reports = sum(t["count"] for t in tasks)
    points = _total(mine)
    attendance = _attendance(person.attendance_records.filter(date__year=year).values_list("status", flat=True))

    # Место показываем только тем, кто в верхней половине: итоги года должны радовать
    totals = dict(club.filter(volunteer__in=club_members()).values("volunteer").annotate(total=Sum("earned"))
                  .filter(total__gt=0).values_list("volunteer", "total"))
    top_percent = None
    if points > 0 and len(totals) >= 10:
        percent = max(1, round((sum(t > points for t in totals.values()) + 1) * 100 / len(totals)))
        top_percent = percent if percent <= 50 else None

    best = max(months, key=lambda m: m["points"])
    return {
        "year": year,
        "name": person.name or person.login,
        "photo": _photo(person),
        "points": float(points),
        "reports": reports,
        "months": months,
        "best_month": best["month"] if best["points"] > 0 else None,
        "favourite": tasks and {"title": tasks[0]["task__title"],
                                "title_en": tasks[0]["task__title_en"] or tasks[0]["task__title"],
                                "count": tasks[0]["count"]} or None,
        "visits": attendance["came"],
        "teams": list(_groups(person).values()),
        "soulmate": _soulmate(person, points, totals),
        "persona": _persona(reports, tasks, months, attendance) if reports or attendance["came"] else None,
        "top_percent": top_percent,
        "club": {
            "reports": club.filter(earned__gt=0).count(),
            "volunteers": club_members().count(),
            "projects": Project.objects.filter(is_published=True, time_start__year=year, time_start__lte=timezone.now()).count(),
        },
    }
