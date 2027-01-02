"""Место учёбы и год рождения из свободного текста анкеты.

Люди пишут одну школу по-разному: «Школа 24», «ОШ24», «СОШ №24, 10 класс». Здесь всё это
приводится к одному ключу, по которому панель президента собирает заявки вместе.
Если понять ответ нельзя, возвращаем None: лучше показать «не распознано», чем угадать неверно.
"""
import re
from datetime import date
from typing import NamedTuple

from django.utils import timezone


class School(NamedTuple):
    key: str     # одинаковый у разных написаний
    name: str    # что показать президенту
    number: int | None = None


# «школа», «ОШ», «СОШ», «ШГ», «УВК», «мектеп», «school»... Номера у них в городе общие
SCHOOL = (r"(?:шк[оа]л\w*|шк|с?о?ош|сш|с?шг|шгл?|шл|нш|фмшл?|увк|уг|гимн\w*|лице\w*|мекте[пб]\w*"
          r"|schools?|sch|shkola\w*|gymnasium|gimnazi\w*|lyceum|licey|lycee|mektep\w*)")
# Слова между «школой» и номером: «школа-гимназия №5», «24-орто мектеп»
GLUE = r"(?:[\s\-–—.,:№#()«»\"]|номер\w*|орто|средн\w*|общеобразовательн\w*|им\b)*"
NUMBER_SIGN = r"(?:№|#|\bномер\b|\bno?\b\.?|\bн\b\.?)"
NUMBER = r"(?<!\d)([1-9]\d{0,2})(?!\d)"

GRADE_WORD = r"(?:класс\w*|клас|кл|сынып\w*|grade|class)"
ORDINAL = r"(?:\s*[-–]?\s*(?:ый|ой|ий|й|го|ом|м|я|ая|th))?"
LETTER = r"(?:\s*[-–]?\s*[«\"'(]?\s*[а-яa-z]\s*[»\"')]?)?"
COURSE = re.compile(
    rf"\b[1-6]{ORDINAL}\s*[-–]?\s*(?:курс\w*|course|year)\b|\b(?:курс\w*|course|year)\s*[:\-–]?\s*[1-6]\b", re.I)
GRADE = re.compile(rf"\b(?:1[0-2]|[1-9]){ORDINAL}{LETTER}\s*[-–]?\s*{GRADE_WORD}\b\.?", re.I)
GRADE_AFTER = re.compile(
    rf"\b{GRADE_WORD}\b\.?\s*[:\-–]?\s*(?:1[0-2]|[1-9])(?!\d){LETTER}(?![\w])(?!{GLUE}{SCHOOL}\b)", re.I)
# «10А», «11-б», «9 "В"»
GRADE_LETTER = re.compile(
    r"(?<![\d№#])(?:1[0-2]|[1-9])(?:\s*[-–]?\s*[«\"'][а-еa-g][»\"']|\s*[-–]\s*[а-еa-g]\b|[а-еa-g]\b)", re.I)

AGE = re.compile(r"\b\d{1,2}\s*(?:лет|года?|жаш\w*|years?)\b", re.I)

COLLEGE = re.compile(r"\b(?:колледж\w*|college|пту|техникум\w*|проф\w*[\s\-]*лице\w*|училищ\w*)\b", re.I)
LYCEUM = re.compile(r"\b(?:лице\w*|гимнази\w*)\b", re.I)

UNIVERSITIES = [(key, name, re.compile(rf"\b(?:{words})", re.I)) for key, name, words in (
    ("krsu", "КРСУ", r"крсу\b|krsu\b|[\w\-]*славянск\w* универ"),
    ("auca", "АУЦА", r"ауца\b|auca\b|американск\w* универ"),
    ("oshgu", "ОшГУ", r"ошгу\b|oshsu\b|ошск\w* гос"),
    ("kgtu", "КГТУ (Политех)", r"кгту\b|kstu\b|политех\w*|раззаков\w*"),
    ("kgma", "КГМА", r"кгма\b|ksma\b|мед\w*[\s.\-]*академи\w*|ахунбаев\w*"),
    ("bgu", "БГУ", r"бгу\b|bsu\b|карасаев\w*|бишкекск\w* гос"),
    ("manas", "КТУ «Манас»", r"(?:кту|ktu|ktmu)\b|(?:университет\w*|унив\w*)[\s\"«]*манас\w*|манас\w*[\s\"»]*универ"),
    ("alatoo", "Ала-Тоо (МУА)", r"(?:муа|муат|aiu)\b|(?:университет\w*|international)[\s\"«]*ала[\s\-]*тоо|ала[\s\-]*тоо[\s\"»]*(?:универ|междунар)|ala[\s\-]*too"),
    ("kgu", "КГУ им. Арабаева", r"кгу\b|ksu\b|арабаев\w*"),
    ("knau", "КНАУ", r"кнау\b|скрябин\w*|аграрн\w* универ"),
    ("kgua", "КГЮУ", r"кгю[ау]\b|юридическ\w* (?:академи|универ)"),
    ("muk", "МУК", r"мук\b|iuk\b|международн\w* университет\w* (?:кыргызстан|кр\b)"),
    ("keu", "КЭУ", r"кэу\b|экономическ\w* универ|рыскулбеков\w*"),
    ("knu", "КНУ", r"кну\b|knu\b|баласагын\w*|национальн\w* универ"),
)]

# Слова, которые не отличают одно место учёбы от другого
NOISE = re.compile(
    rf"(?<!\w)(?:{SCHOOL}|{GRADE_WORD}|курс\w*|имени|им|номер|город\w*|г|гор|бишкек\w*|bishkek|кыргызстан\w*|кр"
    r"|частн\w*|средн\w*|общеобразовательн\w*|орто|учусь|учус|обучаюсь|учеб\w*|учени\w*|студент\w*"
    r"|заканчива\w*|законч\w*|окончи\w*|перехо\w*|перешл\w*|выпускни\w*|сейчас|место|название|в|во|на|из|и|я|the|of|in|at"
    r"|перв\w*|втор\w*|трет\w*|четверт\w*|пят\w*|шест\w*|седьм\w*|восьм\w*|девят\w*|десят\w*|одиннадцат\w*"
    r"|международн\w*|international|private|турецк\w*|к[ыи]рг[ыи]зс?ко|нет|да|не|нигде|none)(?!\w)", re.I)

TOWN = re.compile(
    r"(?<!\w)(?:г\.\s*|гор\.\s*|город\w*\s+|с\.\s*|село\s+|пгт\.?\s*)([а-я][а-я\-]+)"
    r"|(?<!\w)(кант|токмо[кг]|кара-балт[аы]|сокулук|беловодск\w*|лебединовк\w*|новопокровк\w*|каракол|нарын|талас"
    r"|джалал-абад|жалал-абад|баткен|балыкчы|узген|маевк\w*|военно-антоновк\w*)(?!\w)", re.I)

LOOKALIKE = str.maketrans("ABCEHKMOPTXaceopxy", "АВСЕНКМОРТХасеорху")
LATIN = {**dict(zip("абвгдезийклмнопрстуфхыэ", "abvgdeziiklmnoprstufhie")),
         "ж": "j", "ц": "ts", "ч": "ch", "ш": "sh", "щ": "sh", "ъ": "", "ь": "", "ю": "yu", "я": "ya",
         "ө": "o", "ү": "u", "ң": "n"}


def parse_school(text):
    """«ОШ24, 10 класс» -> School("n24", "Школа №24", 24). Не поняли — None."""
    text = " ".join(str(text or "").replace("ё", "е").replace("Ё", "Е").split())
    # Латинская «O» в «OШ24»
    text = re.sub(r"\w*[а-яА-Я]\w*", lambda m: m.group().translate(LOOKALIKE), text)
    text, had_grade = _without_grade(text)
    text = re.sub(r"(?<=[^\W\d_])(?=\d)|(?<=\d)(?=[^\W\d_])", " ", text)  # ОШ24 -> ОШ 24

    college = COLLEGE.search(text)
    number = _school_number(text, had_grade)
    if number and college:
        title = college.group().capitalize()
        return School(f"c{number}:{_latin(title)[:4]}", f"{title} №{number}", number)
    university = next(((key, name) for key, name, pattern in UNIVERSITIES if pattern.search(text)), None)
    if number and not (university and not _has_marked_number(text)):
        town = _town(text)
        if town:
            return School(f"n{number}:{_latin(town)}", f"Школа №{number}, {town}", number)
        return School(f"n{number}", f"Школа №{number}", number)
    if university:
        key, name = university
        if college or LYCEUM.search(text):
            kind = "Колледж" if college else "Лицей"
            return School(f"u:{key}:{_latin(kind)}", f"{kind}, {name}")
        return School(f"u:{key}", name)
    return _named(text)


def _without_grade(text):
    cleaned = COURSE.sub(" , ", AGE.sub(" , ", text))

    def grade(match):
        # «Школа 10 класс 11»: здесь 10 — номер школы, а класс идёт следом
        before = cleaned[:match.start()]
        if re.search(rf"\b{SCHOOL}{GLUE}$", before, re.I) and GRADE_AFTER.match(cleaned, _word_start(match)):
            return match.group()
        return " , "

    result = GRADE.sub(grade, cleaned)
    result = GRADE_AFTER.sub(" , ", result)
    result = GRADE_LETTER.sub(" , ", result)
    return result, result != text


def _word_start(match):
    return match.start() + re.search(GRADE_WORD, match.group(), re.I).start()


def _marked(text):
    """Номера, рядом с которыми есть «№» или слово «школа», самые надёжные первыми."""
    found = []
    for pattern in (rf"{NUMBER_SIGN}\s*{NUMBER}", rf"{NUMBER}{ORDINAL}(?!\w){GLUE}\b{SCHOOL}\b",
                    rf"\b{SCHOOL}\b{GLUE}{NUMBER}"):
        found.append([int(n) for n in re.findall(pattern, text, re.I)])
    return found


def _has_marked_number(text):
    return any(_marked(text))


def _school_number(text, had_grade):
    signed, before, after = _marked(text)
    if signed:
        return signed[0]
    near = before + after
    if near:
        # «24 школа 11»: 11 — это класс, номер школы больше
        return next((n for n in near if n > 12), near[0])

    numbers = [int(n) for n in re.findall(NUMBER, text)]
    if not numbers:
        return None
    has_school = re.search(rf"\b{SCHOOL}\b", text, re.I)
    only_numbers = not re.search(r"[^\W\d_]{2,}", NOISE.sub(" ", text))
    if not has_school and not only_numbers:
        return None  # «Билимкана 2»: название важнее числа
    big = [n for n in numbers if n > 12]
    if len(big) == 1:
        return big[0]
    # Одинокое «10» без слова «школа» может быть и классом
    return numbers[0] if len(numbers) == 1 and (has_school or had_grade) else None


def _town(text):
    for match in TOWN.finditer(text):
        town = match.group(1) or match.group(2)
        if not town.lower().startswith("бишкек"):
            return town.capitalize()
    return ""


def _named(text):
    words = re.findall(r"[^\W\d_]+|\d+", NOISE.sub(" ", text))
    words = [w for w in words if len(w) > 1 and not w.isdigit()]
    if not words or len(words) > 5:  # длинный рассказ — это не название
        return None
    key = " ".join(sorted({_latin(w) for w in words}))
    name = " ".join(w if w.isupper() else w[0].upper() + w[1:] for w in words)
    return School(f"s:{key}", name)


def _latin(text):
    """Кириллица и латиница к одному виду: «Билимкана» и «Bilimkana»."""
    text = "".join(LATIN.get(ch, ch) for ch in text.lower())
    return text.replace("y", "i").replace("kh", "h").replace("x", "ks").replace("c", "k").replace("w", "v")


# ---------- год рождения ----------

def parse_birth_year(text):
    """Год рождения из «2010-05-17», «17.05.2010», «17 мая 2010», «17.05.10». Не поняли — None."""
    text = str(text or "").strip()
    this_year = timezone.localdate().year

    def sane(year):
        return year if this_year - 100 <= year <= this_year - 5 else None

    years = {int(y) for y in re.findall(r"(?<!\d)(?:19|20)\d\d(?!\d)", text)}
    if years:
        return sane(years.pop()) if len(years) == 1 else None
    digits = re.sub(r"\D", "", text)
    if len(digits) == 8:  # 17052010 или 20100517
        readings = ((digits[4:], digits[2:4], digits[:2]), (digits[:4], digits[4:6], digits[6:]))
        found = {year for year in (_year_of(*parts) for parts in readings) if year and sane(year)}
        return found.pop() if len(found) == 1 else None
    short = re.fullmatch(r"(\d{1,2})[./](\d{1,2})[./](\d\d)\D*", text)
    if short:
        day, month, year = short.groups()
        year = _year_of(2000 + int(year), month, day)
        return year and (sane(year) or sane(year - 100))
    return None


def _year_of(year, month, day):
    try:
        return date(int(year), int(month), int(day)).year
    except ValueError:
        return None
