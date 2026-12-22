"""
Журнал изменений в стиле GitHub: слева «было» (красным), справа «стало» (зелёным).
Доступен только главным администраторам (суперпользователям).
"""
import difflib
from datetime import datetime, timedelta

from django.contrib.admin.views.decorators import staff_member_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import redirect, render
from django.utils import timezone
from django.utils.html import escape
from django.utils.safestring import mark_safe

from .models import ActionLog

PAGE_SIZE = 30
CONTEXT_LINES = 3


def _inline(old, new):
    """Подсветка изменённых слов внутри строки, как в GitHub."""
    a, b = old.split(" "), new.split(" ")
    left, right = [], []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        a_part, b_part = escape(" ".join(a[i1:i2])), escape(" ".join(b[j1:j2]))
        if tag == "equal":
            left.append(a_part)
            right.append(b_part)
        else:
            if a_part:
                left.append(f'<span class="hl-del">{a_part}</span>')
            if b_part:
                right.append(f'<span class="hl-add">{b_part}</span>')
    return mark_safe(" ".join(left)), mark_safe(" ".join(right))


def _row(kind, old_no=None, old=None, new_no=None, new=None):
    return {"kind": kind, "old_no": old_no, "old": old, "new_no": new_no, "new": new}


def split_diff(old, new):
    """Строки для таблицы «было | стало». kind: same / change / del / add / gap."""
    old_lines = old.split("\n") if old != "" else []
    new_lines = new.split("\n") if new != "" else []
    rows = []
    matcher = difflib.SequenceMatcher(None, old_lines, new_lines, autojunk=False)
    for group_idx, group in enumerate(matcher.get_grouped_opcodes(CONTEXT_LINES)):
        if group_idx:
            rows.append(_row("gap"))
        for tag, i1, i2, j1, j2 in group:
            if tag == "equal":
                for k in range(i2 - i1):
                    rows.append(_row("same", i1 + k + 1, old_lines[i1 + k], j1 + k + 1, new_lines[j1 + k]))
                continue
            size = max(i2 - i1, j2 - j1)
            for k in range(size):
                has_old, has_new = i1 + k < i2, j1 + k < j2
                o = old_lines[i1 + k] if has_old else None
                n = new_lines[j1 + k] if has_new else None
                if has_old and has_new:
                    o, n = _inline(o, n)
                    rows.append(_row("change", i1 + k + 1, o, j1 + k + 1, n))
                elif has_old:
                    rows.append(_row("del", i1 + k + 1, o, None, None))
                else:
                    rows.append(_row("add", None, None, j1 + k + 1, n))
    return rows


def build_entry(log):
    fields = []
    for name, change in log.get_changes().items():
        old, new = str(change.get("old", "")), str(change.get("new", ""))
        fields.append({
            "name": name,
            "label": change.get("label") or name,
            "rows": split_diff(old, new),
        })
    return {"log": log, "fields": fields}


def _parse_date(value):
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None


@staff_member_required
def logs_view(request):
    """Полный журнал: изменения из админки и с сайта. Только суперпользователь."""
    if not request.user.is_superuser:
        raise PermissionDenied("Журнал изменений доступен только главному администратору.")
    return _journal(request, admin_only=False)


@staff_member_required
def admin_changes_view(request):
    """Только изменения, сделанные в админке. Для всех, у кого есть доступ в админку."""
    return _journal(request, admin_only=True)


def _journal(request, admin_only):
    qs = ActionLog.objects.select_related("user").order_by("-timestamp")
    if admin_only:
        qs = qs.filter(source="admin")
    q = request.GET.get("q", "").strip()
    model = request.GET.get("model", "")
    action = request.GET.get("action", "")
    source = request.GET.get("source", "")
    date_from = _parse_date(request.GET.get("from"))
    date_to = _parse_date(request.GET.get("to"))

    if q:
        cond = Q(user_repr__icontains=q) | Q(object_repr__icontains=q) | Q(changes__icontains=q)
        if q.isdigit():
            cond |= Q(object_id=int(q))
        qs = qs.filter(cond)
    if model:
        qs = qs.filter(model_label=model)
    if action in dict(ActionLog.ACTION_CHOICES):
        qs = qs.filter(action=action)
    if not admin_only and source in dict(ActionLog.SOURCE_CHOICES):
        qs = qs.filter(source=source)
    tz = timezone.get_current_timezone()
    if date_from:
        qs = qs.filter(timestamp__gte=timezone.make_aware(datetime.combine(date_from, datetime.min.time()), tz))
    if date_to:
        qs = qs.filter(timestamp__lt=timezone.make_aware(
            datetime.combine(date_to + timedelta(days=1), datetime.min.time()), tz))

    page = Paginator(qs, PAGE_SIZE).get_page(request.GET.get("page"))
    base = ActionLog.objects.filter(source="admin") if admin_only else ActionLog.objects.all()
    models = (base.exclude(model_label="").order_by()
              .values_list("model_label", "model_name").distinct())
    params = request.GET.copy()
    params.pop("page", None)

    return render(request, "logs/logs.html", {
        "title": "Изменения в админке" if admin_only else "Журнал изменений",
        "admin_only": admin_only,
        "page_url": request.path,
        "entries": [build_entry(log) for log in page.object_list],
        "page": page,
        "models": sorted(set(models), key=lambda m: m[1].lower()),
        "actions": ActionLog.ACTION_CHOICES,
        "sources": ActionLog.SOURCE_CHOICES,
        "f": {"q": q, "model": model, "action": action, "source": source,
              "from": request.GET.get("from", ""), "to": request.GET.get("to", "")},
        "query": params.urlencode(),
        "total": page.paginator.count,
    })


def old_logs_redirect(request):
    return redirect("system_logs")
