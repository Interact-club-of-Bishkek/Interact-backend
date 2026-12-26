"""Общее для выгрузок в Excel."""
import re


def safe_text(cell, value):
    """Пишет текст как текст: Excel не принимает управляющие символы, а «=» в начале считает формулой."""
    cell.value = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", value)
    cell.data_type = "s"


def sheet_name(name, taken):
    """Имя вкладки: до 31 символа, без запрещённых знаков и повторов."""
    base = re.sub(r"[\[\]:*?/\\\x00-\x1f]", " ", name).strip(" '") or "Без названия"
    result, number = base[:31], 2
    while result.lower() in taken:
        suffix = f" ({number})"
        result, number = base[:31 - len(suffix)] + suffix, number + 1
    taken.add(result.lower())
    return result
