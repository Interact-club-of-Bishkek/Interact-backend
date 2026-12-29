"""Касса в Excel: общая сводка и по вкладке на каждый проект."""
from io import BytesIO

from django.utils import timezone
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from interact.excel import safe_text, sheet_name

SUMMARY = [("Проект", 40), ("Доходы, сом", 16), ("Расходы, сом", 16), ("Остаток, сом", 16), ("Расходов без чека", 14)]
ENTRIES = [("Дата", 13), ("Доход или расход", 13), ("От кого или на что", 50), ("Сумма, сом", 16), ("Чек", 10),
           ("Кто записал", 28)]
MONEY = "#,##0.00"

HEAD_FILL = PatternFill("solid", fgColor="1E3A5F")
TOTAL_FILL = PatternFill("solid", fgColor="E8EEF7")
KIND_COLORS = {"income": "166534", "expense": "991B1B"}
LINE = Side(style="thin", color="D5DBE5")
BOX = Border(left=LINE, right=LINE, top=LINE, bottom=LINE)


def _write(sheet, row, values, *, bold=False, color="1F2937", fill=None):
    for column, value in enumerate(values, 1):
        cell = sheet.cell(row, column)
        if isinstance(value, str):
            safe_text(cell, value)
        else:
            cell.value = value
        cell.font = Font(name="Calibri", size=11, bold=bold, color=color)
        cell.alignment = Alignment(wrap_text=True, vertical="center")
        cell.border = BOX
        if fill:
            cell.fill = fill


def _start(sheet, title, columns):
    """Заголовок, шапка таблицы и ширина столбцов. Таблица начинается с 4-й строки."""
    safe_text(sheet["A1"], title)
    sheet["A1"].font = Font(name="Calibri", size=16, bold=True, color="1F2937")
    sheet["A2"] = f"Interact Club of Bishkek, выгрузка {timezone.localdate():%d.%m.%Y}"
    sheet["A2"].font = Font(name="Calibri", size=11, color="6B7280")
    _write(sheet, 4, [name for name, _ in columns], bold=True, color="FFFFFF", fill=HEAD_FILL)
    sheet.row_dimensions[4].height = 32
    for number, (_, width) in enumerate(columns, 1):
        sheet.column_dimensions[get_column_letter(number)].width = width
    sheet.freeze_panes = "A5"
    sheet.sheet_view.showGridLines = False
    sheet.page_setup.orientation = "landscape"
    sheet.page_setup.paperSize = sheet.PAPERSIZE_A4
    sheet.page_setup.fitToHeight = 0
    sheet.sheet_properties.pageSetUpPr.fitToPage = True


def _project(sheet, project):
    _start(sheet, project.name, ENTRIES)
    row = 4
    for row, entry in enumerate(reversed(project.cash_entries.all()), 5):
        author = entry.created_by
        receipt = "есть" if entry.receipt else "нет" if entry.kind == "expense" else ""
        _write(sheet, row, [entry.date, entry.get_kind_display(), entry.title, entry.amount, receipt,
                            (author.name or author.login) if author else ""])
        sheet.cell(row, 1).number_format = "DD.MM.YYYY"
        sheet.cell(row, 2).font = Font(name="Calibri", size=11, bold=True, color=KIND_COLORS[entry.kind])
        sheet.cell(row, 4).number_format = MONEY
    for label, value in (("Доходы", project.income), ("Расходы", project.expense),
                         ("Остаток", project.income - project.expense)):
        row += 1
        _write(sheet, row, ["", "", label, value, "", ""], bold=True, fill=TOTAL_FILL)
        sheet.cell(row, 4).number_format = MONEY


def workbook(projects):
    projects = list(projects)
    book = Workbook()
    summary, taken = book.active, set()
    summary.title = sheet_name("Сводка", taken)
    _start(summary, "Касса проектов", SUMMARY)
    rows = [[p.name, p.income, p.expense, p.income - p.expense, p.no_receipt] for p in projects]
    total = ["Итого", *(sum(row[column] for row in rows) for column in range(1, 5))]
    for row, values in enumerate([*rows, total], 5):
        last = values is total
        _write(summary, row, values, bold=last, fill=TOTAL_FILL if last else None)
        for column in (2, 3, 4):
            summary.cell(row, column).number_format = MONEY
    for project in projects:
        _project(book.create_sheet(sheet_name(project.name, taken)), project)
    output = BytesIO()
    book.save(output)
    return output.getvalue()
