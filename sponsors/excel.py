"""База спонсоров в Excel: сводка и по вкладке на каждое направление или команду."""
import re
from io import BytesIO
from math import ceil

from django.utils import timezone
from openpyxl import Workbook
from openpyxl.formatting.rule import DataBarRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from .roles import roles_of
from .services import parent_of, person_name, plan_of, report

HEADER = ["Спонсор", "Номер / инста / ссылка", "Вердикт", "Комментарий", "Волонтёр", "Последняя отметка"]
WIDTHS = [30, 32, 20, 48, 26, 20]
SUMMARY = ["Проект", "Мини-команда", "Направление / команда", "Дедлайн каждый день", "Всего", "Согласие", "Отказ",
           "На рассмотрении", "Ожидает внимания", "Не отмечено сегодня", "Доля согласий"]
SUMMARY_WIDTHS = [30, 30, 26, 14, 10, 12, 10, 16, 14, 14, 20]
COUNTS = ["total", "agreed", "rejected", "review", "pending", "waiting_today"]

FONT = "Calibri"
INK, MUTED, ACCENT = "1F2937", "6B7280", "1D4ED8"
HEAD_FILL = PatternFill("solid", fgColor="1E3A5F")
BAND_FILL = PatternFill("solid", fgColor="E8EEF7")
STRIPE_FILL = PatternFill("solid", fgColor="F7F9FC")
# Цвета вердиктов: фон и текст
VERDICTS = {"agreed": ("C6EFCE", "166534"), "rejected": ("FFC7CE", "991B1B"), "review": ("FFEB9C", "854D0E"),
            "pending": ("E5E7EB", "374151")}
LINE = Side(style="thin", color="D5DBE5")
BOX = Border(left=LINE, right=LINE, top=LINE, bottom=LINE)


def _font(**extra):
    return Font(**{"name": FONT, "size": 11, "color": INK, **extra})


def _write(sheet, row, values, *, font=None, fill=None, border=BOX, center=()):
    for column, value in enumerate(values, 1):
        cell = sheet.cell(row, column)
        if isinstance(value, str):
            # Excel не принимает управляющие символы, а текст с «=» в начале считает формулой
            cell.value = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", value)
            cell.data_type = "s"
        else:
            cell.value = value
        cell.alignment = (Alignment(wrap_text=True, vertical="center", horizontal="center") if column in center
                          else Alignment(wrap_text=True, vertical="center", horizontal="left", indent=1))
        cell.font = font or _font()
        if border:
            cell.border = border
        if fill:
            cell.fill = fill


def _head(sheet, row, values, center=()):
    _write(sheet, row, values, font=_font(bold=True, color="FFFFFF"), fill=HEAD_FILL, center=center)
    sheet.row_dimensions[row].height = 34


def _line(sheet, row, text, columns, height, *, font, fill=None):
    """Строка текста на всю ширину таблицы."""
    _write(sheet, row, [text] + [None] * (columns - 1), font=font, fill=fill, border=None)
    sheet.merge_cells(start_row=row, start_column=1, end_row=row, end_column=columns)
    sheet.cell(row, 1).alignment = Alignment(vertical="center", horizontal="left", indent=1 if fill else 0)
    sheet.row_dimensions[row].height = height


def _title(sheet, title, subtitle, columns):
    _line(sheet, 1, title, columns, 32, font=_font(bold=True, size=18))
    _line(sheet, 2, subtitle, columns, 20, font=_font(color=MUTED))


def _height(values, widths):
    """Высота строки под перенос текста: сам Excel её при открытии файла не всегда пересчитывает."""
    lines = max(sum(ceil(max(len(part), 1) / (width - 3)) for part in value.split("\n"))
                for value, width in zip(values, widths))
    return min(max(24, 15 * lines + 9), 400)


def _link(text):
    """Адрес для ячейки, где записан один контакт."""
    text = text.strip()
    if re.fullmatch(r"https?://\S+", text, re.I):
        return text
    if re.fullmatch(r"(www\.|instagram\.com/|t\.me/|wa\.me/)\S+", text, re.I):
        return f"https://{text}"
    if re.fullmatch(r"@[\w.]+", text, re.ASCII):
        return f"https://instagram.com/{text[1:]}"
    if re.fullmatch(r"\+?[\d\s()-]{9,20}", text):
        return "tel:" + re.sub(r"[^\d+]", "", text)
    return None


def _sheet_name(name, taken):
    """Имя вкладки: до 31 символа, без запрещённых знаков и повторов."""
    base = re.sub(r"[\[\]:*?/\\\x00-\x1f]", " ", name).strip(" '") or "Без названия"
    result, number = base[:31], 2
    while result.lower() in taken:
        suffix = f" ({number})"
        result, number = base[:31 - len(suffix)] + suffix, number + 1
    taken.add(result.lower())
    return result


def _team_block(sheet, row, team, today):
    plan, numbers, columns = plan_of(team), report(team, today), len(HEADER)
    leaders = [person_name(m.volunteer) for m in team.memberships.all() if "mini_curator" in roles_of(m)]
    about = [f"Проект: {plan.project.name if plan and plan.project else 'не указан'}",
             f"Мини-куратор: {', '.join(leaders) or 'не назначен'}",
             f"Дедлайн: каждый день в {plan.deadline:%H:%M}" if plan and plan.deadline else "Дедлайн: не поставлен"]
    totals = [f"Всего: {numbers['total']}", f"Согласие: {numbers['agreed']}", f"На рассмотрении: {numbers['review']}",
              f"Отказ: {numbers['rejected']}", f"Ожидает внимания: {numbers['pending']}"]
    _line(sheet, row, f"Мини-команда: {team.title}", columns, 28, font=_font(bold=True, size=14), fill=BAND_FILL)
    _line(sheet, row + 1, "    ".join(about), columns, 20, font=_font(), fill=BAND_FILL)
    _line(sheet, row + 2, "    ".join(totals), columns, 22, font=_font(bold=True), fill=BAND_FILL)
    row += 3
    sponsors = sorted(team.sponsors.all(), key=lambda s: (s.created_at, s.pk))
    if not sponsors:
        _line(sheet, row, "Спонсоров пока нет", columns, 24, font=_font(italic=True, color=MUTED))
        return row + 1
    _head(sheet, row, HEADER, center=(3, 6))
    for number, sponsor in enumerate(sponsors):
        row += 1
        last = max((c.date for c in sponsor.checkins.all()), default=None)
        text = [sponsor.sponsor_name, sponsor.contact_info, sponsor.get_status_display(), sponsor.comment or "",
                person_name(sponsor.assigned_volunteer) or "Не назначен"]
        _write(sheet, row, [*text, last], fill=STRIPE_FILL if number % 2 else None, center=(3, 6))
        sheet.row_dimensions[row].height = _height(text, WIDTHS)
        sheet.cell(row, 1).font = _font(bold=True)
        sheet.cell(row, 6).number_format = "DD.MM.YYYY"
        if not sponsor.assigned_volunteer_id:
            sheet.cell(row, 5).font = _font(italic=True, color=MUTED)
        if link := _link(sponsor.contact_info):
            sheet.cell(row, 2).hyperlink = link
            sheet.cell(row, 2).font = _font(color=ACCENT, underline="single")
        if colors := VERDICTS.get(sponsor.status):
            sheet.cell(row, 3).fill = PatternFill("solid", fgColor=colors[0])
            sheet.cell(row, 3).font = _font(bold=True, color=colors[1])
    return row + 1


def _summary(sheet, teams, today, subtitle):
    columns, center = len(SUMMARY), range(4, len(SUMMARY) + 1)

    def project_name(team):
        plan = plan_of(team)
        return plan.project.name if plan and plan.project else "Без проекта"

    _title(sheet, "Отчёт по спонсорам", subtitle, columns)
    _head(sheet, 4, SUMMARY, center)
    row, total = 4, dict.fromkeys(COUNTS, 0)
    for row, team in enumerate(sorted(teams, key=lambda t: (project_name(t), t.title)), 5):
        numbers, plan = report(team, today), plan_of(team)
        names = [project_name(team), team.title, parent_of(team)[1]]
        _write(sheet, row, [*names, f"{plan.deadline:%H:%M}" if plan and plan.deadline else "",
                            *(numbers[key] for key in COUNTS), numbers["agreed"] / (numbers["total"] or 1)],
               fill=STRIPE_FILL if row % 2 == 0 else None, center=center)
        sheet.row_dimensions[row].height = _height(names, SUMMARY_WIDTHS)
        sheet.cell(row, 2).font = _font(bold=True)
        for key in COUNTS:
            total[key] += numbers[key]
    if teams:
        sheet.auto_filter.ref = f"A4:{get_column_letter(columns)}{row}"
        # Границы заданы числами: иначе самая большая доля всегда рисуется полной полосой
        sheet.conditional_formatting.add(f"K5:K{row}", DataBarRule("num", 0, "num", 1, color="86D29B"))
    row += 1
    _write(sheet, row, ["Итого", "", "", "", *total.values(), total["agreed"] / (total["total"] or 1)],
           font=_font(bold=True), fill=BAND_FILL, center=center)
    sheet.row_dimensions[row].height = 28
    for line in range(5, row + 1):
        sheet.cell(line, columns).number_format = "0%"
    sheet.freeze_panes = "A5"


def workbook(teams):
    today = timezone.localdate()
    subtitle = f"Interact Club of Bishkek, выгрузка {today:%d.%m.%Y}"
    book = Workbook()
    summary = book.active
    taken = set()
    summary.title = _sheet_name("Отчёт", taken)
    _summary(summary, teams, today, subtitle)

    groups = {}
    for team in teams:
        groups.setdefault(parent_of(team), []).append(team)
    for (_, name), own in sorted(groups.items(), key=lambda item: item[0][1]):
        sheet = book.create_sheet(_sheet_name(name, taken))
        _title(sheet, name, subtitle, len(HEADER))
        sheet.freeze_panes = "A3"
        row = 4
        for team in own:
            row = _team_block(sheet, row, team, today) + 2  # отступ между таблицами

    for sheet in book:
        for column, width in enumerate(SUMMARY_WIDTHS if sheet is summary else WIDTHS, 1):
            sheet.column_dimensions[get_column_letter(column)].width = width
        sheet.sheet_view.showGridLines = False
        sheet.page_setup.orientation = "landscape"
        sheet.page_setup.paperSize = sheet.PAPERSIZE_A4
        sheet.page_setup.fitToHeight = 0
        sheet.sheet_properties.pageSetUpPr.fitToPage = True

    output = BytesIO()
    book.save(output)
    return output.getvalue()
