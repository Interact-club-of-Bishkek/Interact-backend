"""Итоговая таблица баллов в Excel: общий рейтинг и по вкладке на каждое направление.

Суммы записаны числами, а не формулами: openpyxl не считает формулы, и в предпросмотре
на телефоне или в Telegram вместо баллов были бы пустые ячейки.
"""
from collections import defaultdict
from decimal import Decimal
from io import BytesIO

from django.db.models import Prefetch
from django.utils import timezone
from openpyxl import Workbook
from openpyxl.formatting.rule import DataBarRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter, quote_sheetname
from openpyxl.worksheet.hyperlink import Hyperlink

from directions.models import VolunteerDirection
from interact.excel import safe_text, sheet_name

from .models import ActivitySubmission, Volunteer

# Цвет направления ищем по сокращению в названии, остальным даём цвет из запасных по очереди
DIRECTION_COLORS = {
    "СС": "0070C0", "ЭКО": "00873E", "ОНКО": "7030A0", "ЛОВЗ": "FFC000",
    "КЦ": "D62828", "МС": "E26B0A", "ДП": "31869B", "ДД": "1F497D",
}
SPARE_COLORS = ["2A6F97", "8C4A6B", "4F7942", "A65E2E", "5B5EA6", "2B7A78"]

INK, MUTED, NAVY = "1B2A41", "6B7785", "14304F"
MEDALS = {1: "FFD54A", 2: "D3DAE1", 3: "E9B384"}
# Те же зоны, что в рейтинге на сайте (YELLOW_MARGIN в bailiff_panel.html)
YELLOW_MARGIN = 3
GREEN, YELLOW, RED = "CDEBD2", "FFF0B8", "F9D0CD"

HEADER_ROW = 4
ROW_HEIGHT = 21  # одинаковая у всех строк, чтобы длинные задания не растягивали рейтинг
NUMBER = "General"  # «0.##» показывает целые с лишней точкой: «48.»
AVERAGE = "0.0"
HAIR = Border(bottom=Side(style="thin", color="DDE3E9"))


def _fill(color):
    return PatternFill("solid", fgColor=color)


def _tint(color, share):
    """Светлый оттенок: share — доля исходного цвета, остальное белый."""
    parts = (int(color[i:i + 2], 16) for i in (0, 2, 4))
    return "".join(f"{round(255 - (255 - part) * share):02X}" for part in parts)


def _text_on(color):
    red, green, blue = (int(color[i:i + 2], 16) for i in (0, 2, 4))
    return INK if red * 0.299 + green * 0.587 + blue * 0.114 > 160 else "FFFFFF"


def _put(sheet, row, column, value, *, bold=False, size=11, color=INK, fill=None, align="left",
         shrink=False, border=None, number_format=None):
    cell = sheet.cell(row, column)
    if isinstance(value, str):
        safe_text(cell, value)
    else:
        cell.value = value
        cell.number_format = number_format or "0"
    cell.font = Font(name="Arial", bold=bold, size=size, color=color)
    cell.alignment = Alignment(horizontal=align, vertical="center", shrink_to_fit=shrink,
                               indent=1 if align == "left" else 0)
    if fill:
        cell.fill = _fill(fill)
    if border:
        cell.border = border
    return cell


def _band(sheet, first, last, title, subtitle, color):
    """Шапка вкладки: название крупно, под ним главное в одну строку."""
    text = _text_on(color)
    for row, value, size, height in ((1, title, 18, 36), (2, subtitle, 10, 22)):
        for column in range(first, last + 1):
            sheet.cell(row, column).fill = _fill(color)
        sheet.merge_cells(start_row=row, start_column=first, end_row=row, end_column=last)
        cell = _put(sheet, row, first, value, bold=row == 1, size=size, color=text, fill=color)
        cell.alignment = Alignment(horizontal="left", vertical="center", indent=1, shrink_to_fit=True)
        sheet.row_dimensions[row].height = height
    sheet.row_dimensions[3].height = 9


def _heads(sheet, first, titles, color):
    for column, (title, align) in enumerate(titles, first):
        _put(sheet, HEADER_ROW, column, title, bold=True, size=10, fill=_tint(color, 0.22), align=align)
    sheet.row_dimensions[HEADER_ROW].height = 28


def _widths(sheet, widths):
    for column, width in enumerate(widths, 1):
        sheet.column_dimensions[get_column_letter(column)].width = width


def _submission_points(submission):
    if submission.points_awarded is not None:
        return submission.points_awarded
    return submission.task.points * submission.quantity


def _ranked(people):
    """[(место, волонтёр)]: по убыванию баллов, при равных баллах место одно."""
    result, place, previous = [], 0, None
    for number, person in enumerate(sorted(people, key=lambda p: (-p.total, p.title.lower())), 1):
        if person.total != previous:
            place, previous = number, person.total
        result.append((place, person))
    return result


def _place(sheet, row, column, place, person):
    medal = MEDALS.get(place) if person.total > 0 else None
    _put(sheet, row, column, place, bold=bool(medal), color=INK if medal else MUTED, fill=medal,
         align="center", border=HAIR)


def _zone(total, average):
    if total >= average:
        return GREEN
    return YELLOW if average - total <= YELLOW_MARGIN else RED


def _average(people):
    return sum((p.total for p in people), Decimal(0)) / len(people)


def _load():
    """Направления с активными волонтёрами. Отключённых (is_active=False) в таблице нет."""
    approved = ActivitySubmission.objects.filter(status="approved").select_related("task__command")
    volunteers = Volunteer.objects.filter(is_active=True, role="volunteer", direction__isnull=False).distinct()
    volunteers = volunteers.prefetch_related(
        "direction", Prefetch("submissions", queryset=approved.order_by("created_at"), to_attr="approved"))

    members, people = defaultdict(list), []
    for person in volunteers:
        person.title = person.name or person.login
        person.total = sum((_submission_points(s) for s in person.approved), Decimal(0))
        people.append(person)
        for direction in person.direction.all():
            members[direction.pk].append(person)

    groups, spare = [], 0
    for direction in VolunteerDirection.objects.order_by("name"):
        if not members[direction.pk]:
            continue
        color = next((c for key, c in DIRECTION_COLORS.items() if key in direction.name.upper()), None)
        if color is None:
            color, spare = SPARE_COLORS[spare % len(SPARE_COLORS)], spare + 1
        groups.append((direction, color, members[direction.pk]))
    return groups, people


def _card(sheet, column, person, color):
    """Задания одного волонтёра: в шапке имя и сумма, ниже задания по командам."""
    sheet.column_dimensions[get_column_letter(column)].width = 54
    sheet.column_dimensions[get_column_letter(column + 1)].width = 10
    sheet.column_dimensions[get_column_letter(column + 2)].width = 3
    text = _text_on(color)
    _put(sheet, HEADER_ROW, column, person.title, bold=True, color=text, fill=color)
    _put(sheet, HEADER_ROW, column + 1, float(person.total), bold=True, color=text, fill=color,
         align="center", number_format=NUMBER)

    categories = defaultdict(list)
    for submission in person.approved:
        command = submission.task.command
        categories[command.title if command else ""].append(submission)

    row = HEADER_ROW + 1
    if not categories:
        _put(sheet, row, column, "Принятых заданий пока нет", color=MUTED)
    # Команды по алфавиту, общие задания в конце
    for category in sorted(categories, key=lambda name: (not name, name)):
        for offset, value in enumerate((category or "Общие задания", "")):
            _put(sheet, row, column + offset, value, bold=True, size=10, fill=_tint(color, 0.14))
        row += 1
        for submission in categories[category]:
            title = submission.task.title + (f" ×{submission.quantity}" if submission.quantity > 1 else "")
            _put(sheet, row, column, title, size=10, shrink=True, border=HAIR)
            _put(sheet, row, column + 1, float(_submission_points(submission)), size=10, align="center",
                 border=HAIR, number_format=NUMBER)
            row += 1


def _direction_sheet(sheet, direction, color, people):
    average = _average(people)
    total = sum((p.total for p in people), Decimal(0))
    _widths(sheet, [2, 9, 36, 11, 11, 3])
    _band(sheet, 2, 5, direction.name,
          f"Волонтёров: {len(people)}     Всего баллов: {total.normalize():f}     Среднее: {average:.1f}", color)
    _heads(sheet, 2, [("Место", "center"), ("Волонтёр", "left"), ("Заданий", "center"), ("Баллы", "center")], color)

    ranking = _ranked(people)
    row = HEADER_ROW + 1
    for place, person in ranking:
        _place(sheet, row, 2, place, person)
        _put(sheet, row, 3, person.title, bold=place <= 3 and person.total > 0, border=HAIR)
        _put(sheet, row, 4, len(person.approved), color=MUTED, align="center", border=HAIR)
        _put(sheet, row, 5, float(person.total), bold=True, fill=_zone(person.total, average), align="center",
             border=HAIR, number_format=NUMBER)
        row += 1

    for column in range(2, 6):
        sheet.cell(row, column).fill = _fill(_tint(color, 0.22))
    _put(sheet, row, 3, "Среднее по направлению", bold=True, fill=_tint(color, 0.22))
    _put(sheet, row, 5, float(average), bold=True, fill=_tint(color, 0.22), align="center", number_format=AVERAGE)
    row += 2
    for zone, meaning in ((GREEN, "Среднее и выше"), (YELLOW, f"До среднего не хватает {YELLOW_MARGIN} баллов или меньше"),
                          (RED, f"До среднего не хватает больше {YELLOW_MARGIN} баллов")):
        sheet.cell(row, 2).fill = _fill(zone)
        _put(sheet, row, 3, meaning, size=9, color=MUTED)
        row += 1

    for index, (_, person) in enumerate(ranking):
        _card(sheet, 7 + index * 3, person, color)

    sheet.sheet_properties.tabColor = color
    # Печатаем сам рейтинг: карточки заданий на лист не поместятся
    sheet.print_area = f"A1:E{row}"
    sheet.page_setup.orientation = "portrait"


def _summary_sheet(sheet, groups, people, names):
    _widths(sheet, [2, 9, 36, 38, 11, 18, 3, 34, 13, 14, 12])
    _band(sheet, 2, 11, "Итоги по баллам",
          f"На {timezone.localdate():%d.%m.%Y}     Активных волонтёров: {len(people)}", NAVY)
    _heads(sheet, 2, [("Место", "center"), ("Волонтёр", "left"), ("Направление", "left"), ("Заданий", "center"),
                      ("Баллы", "left")], NAVY)
    _heads(sheet, 8, [("Направление", "left"), ("Волонтёров", "center"), ("Всего баллов", "center"),
                      ("Среднее", "center")], NAVY)

    row = HEADER_ROW + 1
    for place, person in _ranked(people):
        _place(sheet, row, 2, place, person)
        _put(sheet, row, 3, person.title, bold=place <= 3 and person.total > 0, border=HAIR)
        _put(sheet, row, 4, ", ".join(sorted(d.name for d in person.direction.all())), size=10, color=MUTED,
             shrink=True, border=HAIR)
        _put(sheet, row, 5, len(person.approved), color=MUTED, align="center", border=HAIR)
        _put(sheet, row, 6, float(person.total), bold=True, border=HAIR, number_format=NUMBER)
        row += 1
    if people:
        sheet.conditional_formatting.add(
            f"F{HEADER_ROW + 1}:F{row - 1}",
            DataBarRule(start_type="num", start_value=0, end_type="max", color="8FC1E8", minLength=0, maxLength=100))
    else:
        _put(sheet, row, 3, "Активных волонтёров с направлением пока нет", color=MUTED)

    ordered = sorted(groups, key=lambda group: (-_average(group[2]), group[0].name))
    for line, (direction, color, members) in enumerate(ordered, HEADER_ROW + 1):
        cell = _put(sheet, line, 8, direction.name, bold=True, fill=_tint(color, 0.22),
                    border=Border(left=Side(style="thick", color=color), bottom=HAIR.bottom))
        cell.hyperlink = Hyperlink(ref=cell.coordinate, location=f"{quote_sheetname(names[direction.pk])}!A1",
                                   tooltip="Открыть вкладку направления")
        _put(sheet, line, 9, len(members), align="center", border=HAIR)
        _put(sheet, line, 10, float(sum((p.total for p in members), Decimal(0))), align="center", border=HAIR,
             number_format=NUMBER)
        _put(sheet, line, 11, float(_average(members)), bold=True, align="center", border=HAIR, number_format=AVERAGE)

    sheet.sheet_properties.tabColor = NAVY
    sheet.page_setup.orientation = "landscape"


def points_workbook():
    groups, people = _load()
    book, taken = Workbook(), set()
    summary = book.active
    summary.title = sheet_name("Итоги", taken)
    names = {}
    for direction, color, members in groups:
        names[direction.pk] = sheet_name(direction.name, taken)
        _direction_sheet(book.create_sheet(names[direction.pk]), direction, color, members)
    _summary_sheet(summary, groups, people, names)

    for sheet in book:
        for row in range(HEADER_ROW + 1, sheet.max_row + 1):
            sheet.row_dimensions[row].height = ROW_HEIGHT
        sheet.sheet_view.showGridLines = False
        sheet.freeze_panes = f"A{HEADER_ROW + 1}"
        sheet.print_title_rows = f"{HEADER_ROW}:{HEADER_ROW}"
        sheet.page_setup.paperSize = sheet.PAPERSIZE_A4
        sheet.page_setup.fitToHeight = 0
        sheet.sheet_properties.pageSetUpPr.fitToPage = True

    output = BytesIO()
    book.save(output)
    output.seek(0)
    return output
