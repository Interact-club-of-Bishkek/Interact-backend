"""База спонсоров в Excel: сводка и по вкладке на каждое направление или команду."""
import re
from io import BytesIO

from django.utils import timezone
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

from .services import parent_of, person_name, plan_of, report

HEADER = ["Спонсор", "Номер / инста / ссылка", "Вердикт", "Комментарий", "Волонтёр", "Последняя отметка"]
WIDTHS = [30, 34, 20, 44, 26, 18]
SUMMARY = ["Проект", "Мини-команда", "Направление / команда", "Дедлайн каждый день", "Всего", "Согласие", "Отказ",
           "На рассмотрении", "Ожидает внимания", "Не отмечено сегодня"]
SUMMARY_WIDTHS = [30, 30, 26, 22, 10, 12, 10, 18, 19, 21]

VERDICT_FILLS = {"agreed": "C6EFCE", "rejected": "FFC7CE", "review": "FFEB9C"}
HEAD_FILL = PatternFill("solid", fgColor="1F4E78")
TITLE_FILL = PatternFill("solid", fgColor="DDEBF7")
LINE = Side(style="thin", color="BFBFBF")
BOX = Border(left=LINE, right=LINE, top=LINE, bottom=LINE)


def _write(sheet, row, values, *, font=None, fill=None, border=BOX):
    for column, value in enumerate(values, 1):
        cell = sheet.cell(row, column)
        if isinstance(value, str):
            # Excel не принимает управляющие символы, а текст с «=» в начале считает формулой
            cell.value = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", value)
            cell.data_type = "s"
        else:
            cell.value = value
        cell.alignment = Alignment(wrap_text=True, vertical="top")
        cell.border = border
        if font:
            cell.font = font
        if fill:
            cell.fill = fill


def _head(sheet, row, values):
    _write(sheet, row, values, font=Font(bold=True, color="FFFFFF"), fill=HEAD_FILL)


def _sheet_name(name, taken):
    """Имя вкладки: до 31 символа, без запрещённых знаков и повторов."""
    base = re.sub(r"[\[\]:*?/\\\x00-\x1f]", " ", name).strip(" '") or "Без названия"
    result, number = base[:31], 2
    while result.lower() in taken:
        suffix = f" ({number})"
        result, number = base[:31 - len(suffix)] + suffix, number + 1
    taken.add(result.lower())
    return result


def _date(value):
    return f"{value:%d.%m.%Y}" if value else ""


def _team_block(sheet, row, team):
    plan = plan_of(team)
    title = [f"Мини-команда: {team.title}"]
    if plan and plan.project:
        title.append(f"проект «{plan.project.name}»")
    if plan and plan.deadline:
        title.append(f"дедлайн каждый день в {plan.deadline:%H:%M}")
    sheet.merge_cells(start_row=row, start_column=1, end_row=row, end_column=len(HEADER))
    _write(sheet, row, [", ".join(title)], font=Font(bold=True, size=13), fill=TITLE_FILL, border=None)
    sheet.row_dimensions[row].height = 22
    _head(sheet, row + 1, HEADER)
    row += 2
    sponsors = sorted(team.sponsors.all(), key=lambda s: (s.created_at, s.pk))
    for sponsor in sponsors:
        last = max((c.date for c in sponsor.checkins.all()), default=None)
        _write(sheet, row, [sponsor.sponsor_name, sponsor.contact_info, sponsor.get_status_display(),
                            sponsor.comment or "", person_name(sponsor.assigned_volunteer), _date(last)])
        if color := VERDICT_FILLS.get(sponsor.status):
            sheet.cell(row, 3).fill = PatternFill("solid", fgColor=color)
        row += 1
    if not sponsors:
        _write(sheet, row, ["Спонсоров пока нет"], font=Font(italic=True, color="7F7F7F"), border=None)
        row += 1
    return row


def workbook(teams):
    today = timezone.localdate()
    book = Workbook()
    summary = book.active
    taken = set()
    summary.title = _sheet_name("Отчёт", taken)

    def project_name(team):
        plan = plan_of(team)
        return plan.project.name if plan and plan.project else "Без проекта"

    _head(summary, 1, SUMMARY)
    for row, team in enumerate(sorted(teams, key=lambda t: (project_name(t), t.title)), 2):
        numbers, plan = report(team, today), plan_of(team)
        _write(summary, row, [project_name(team), team.title, parent_of(team)[1],
                              f"{plan.deadline:%H:%M}" if plan and plan.deadline else "", numbers["total"], numbers["agreed"],
                              numbers["rejected"], numbers["review"], numbers["pending"], numbers["waiting_today"]])
    summary.freeze_panes = "A2"

    groups = {}
    for team in teams:
        groups.setdefault(parent_of(team), []).append(team)
    for (_, name), own in sorted(groups.items(), key=lambda item: item[0][1]):
        sheet = book.create_sheet(_sheet_name(name, taken))
        row = 1
        for team in own:
            row = _team_block(sheet, row, team) + 2  # отступ между таблицами

    for sheet in book:
        for column, width in enumerate(SUMMARY_WIDTHS if sheet is summary else WIDTHS):
            sheet.column_dimensions["ABCDEFGHIJ"[column]].width = width
        sheet.page_setup.orientation = "landscape"
        sheet.page_setup.fitToHeight = 0
        sheet.sheet_properties.pageSetUpPr.fitToPage = True

    output = BytesIO()
    book.save(output)
    return output.getvalue()
