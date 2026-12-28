"""Набор волонтёров: приём анкеты с сайта и чтение ответов.

Ответы лежат в JSON вида {"q_12": "..."}. Postgres не хранит порядок ключей в JSON,
поэтому порядок и тексты вопросов всегда берём из самих вопросов набора.
"""
import io
import json
import os
import re
import warnings

from django.core.files.base import ContentFile
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from PIL import Image, ImageOps
from pillow_heif import register_heif_opener

from .models import Recruitment, RecruitmentApplication, RecruitmentAttachment

register_heif_opener()  # фото с iPhone (HEIC), браузеры их не показывают

PHOTO_MAX_SIDE = 2000
VIDEO_EXTENSIONS = {".mp4", ".mov", ".m4v", ".webm", ".3gp", ".mkv", ".avi"}
LABEL_MAX = RecruitmentAttachment._meta.get_field("label").max_length

NAME_WORDS = (("имя", "фио", "name", "фамилия", "зовут"),)
# «Номер» и «контакт» бывают и не про телефон, поэтому смотрим на них во вторую очередь
PHONE_WORDS = (("телефон", "phone", "whatsapp"), ("номер", "контакт"))
NOT_SET = "Не указано"


class FormError(Exception):
    """Анкету нельзя принять. Текст показываем человеку как есть."""


# ---------- приём анкеты ----------

def open_recruitments():
    now = timezone.now()
    return Recruitment.objects.filter(
        Q(start_date__lte=now) | Q(start_date__isnull=True),
        Q(end_date__gte=now) | Q(end_date__isnull=True),
    ).order_by("pk")


def submit_application(slug, raw_answers, files, volunteer=None):
    """Проверяет анкету и сохраняет её вместе с файлами: либо всё, либо ничего.

    files: request.FILES, ключ оканчивается на q_<id вопроса>.
    """
    recruitments = open_recruitments()
    if slug and slug != "undefined":
        recruitments = recruitments.filter(slug=slug)
    recruitment = recruitments.first()
    if recruitment is None:
        raise FormError("Набор закрыт, заявки больше не принимаются.")

    questions = {f"q_{q.id}": q for q in recruitment.questions.all()}
    given = _parse_answers(raw_answers)
    answers = {key: given[key] for key in questions if key in given}

    uploads = {}
    for name in files:
        match = re.search(r"q_\d+$", name)
        question = questions.get(match.group()) if match else None
        if question is None or question.field_type not in ("photo", "video"):
            raise FormError("Анкета изменилась. Обновите страницу и отправьте её ещё раз.")
        uploads.setdefault(match.group(), []).extend(files.getlist(name))

    for key, question in questions.items():
        value = uploads.get(key) if question.field_type in ("photo", "video") else answers.get(key)
        if question.required and _is_empty(value):
            raise FormError(f"Ответьте на обязательный вопрос: «{question.label}»")

    ready = [
        (questions[key], _prepare_file(questions[key], upload))
        for key, items in uploads.items() for upload in items
    ]

    with transaction.atomic():
        application = RecruitmentApplication.objects.create(
            recruitment=recruitment, answers=answers, volunteer=volunteer,
        )
        for question, upload in ready:
            RecruitmentAttachment.objects.create(
                application=application, file=upload, label=question.label[:LABEL_MAX],
            )
    return application


def _parse_answers(raw):
    try:
        answers = json.loads(raw or "{}") if isinstance(raw, str) else raw
    except json.JSONDecodeError:
        answers = None
    if not isinstance(answers, dict) or not all(_is_answer(v) for v in answers.values()):
        raise FormError("Некорректный формат ответов")
    return answers


def _is_answer(value):
    if isinstance(value, list):
        return all(isinstance(item, str) for item in value)
    return value is None or isinstance(value, (str, int, float))


def _is_empty(value):
    return value is None or value == [] or (isinstance(value, str) and not value.strip())


def _prepare_file(question, upload):
    if question.field_type == "photo":
        return _to_jpeg(question, upload)
    if os.path.splitext(upload.name)[1].lower() not in VIDEO_EXTENSIONS:
        raise FormError(f"«{question.label}»: прикрепите видео, например MP4 или MOV.")
    return upload


def _to_jpeg(question, upload):
    """Любое фото, включая HEIC, превращаем в обычный JPEG: ровный, без геометки, разумного размера."""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", Image.DecompressionBombWarning)
            image = Image.open(upload)
            image.draft("RGB", (PHOTO_MAX_SIDE, PHOTO_MAX_SIDE))  # большой JPEG сразу читаем уменьшенным
            profile = image.info.get("icc_profile")
            image = ImageOps.exif_transpose(image)
            image.thumbnail((PHOTO_MAX_SIDE, PHOTO_MAX_SIDE))
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        raise FormError(f"«{question.label}»: не получилось открыть фото. Выберите другое, лучше JPG или PNG.")

    if image.mode != "RGB":
        # Прозрачный фон в JPEG стал бы чёрным
        rgba = image.convert("RGBA")
        image = Image.new("RGB", rgba.size, "white")
        image.paste(rgba, mask=rgba.getchannel("A"))
        profile = None
    out = io.BytesIO()
    image.save(out, "JPEG", quality=88, icc_profile=profile, exif=b"")
    return ContentFile(out.getvalue(), name="photo.jpg")


# ---------- чтение ответов ----------

def answer_rows(application):
    """Ответы в порядке анкеты: [(ключ, текст вопроса, ответ)]."""
    answers = application.answers if isinstance(application.answers, dict) else {}
    rows, seen = [], set()
    for question in application.recruitment.questions.all():
        key = f"q_{question.id}"
        if key in answers:
            rows.append((key, question.label, answers[key]))
            seen.add(key)
    # Ответы на вопросы, которые потом удалили из анкеты
    rows += [(key, key, value) for key, value in answers.items() if key not in seen]
    return rows


def file_label(application, attachment):
    """У старых заявок вместо текста вопроса записан его ключ: q_12."""
    for question in application.recruitment.questions.all():
        if attachment.label == f"q_{question.id}":
            return question.label
    return attachment.label


def name_and_phone(application):
    """ФИО и телефон по текстам вопросов. Не нашлись — первый и второй ответы анкеты."""
    rows = [(label.lower(), value) for _, label, value in answer_rows(application)]
    texts = [str(value).strip() if value is not None and not isinstance(value, list) else "" for _, value in rows]

    def find(word_groups):
        for words in word_groups:
            for (label, _), text in zip(rows, texts):
                if text and any(word in label for word in words):
                    return text
        return ""

    name = find(NAME_WORDS) or (texts[0] if texts else "")
    phone = find(PHONE_WORDS) or (texts[1] if len(texts) > 1 else "")
    return name or NOT_SET, phone or NOT_SET


def applicant_name(application):
    name, _ = name_and_phone(application)
    if name == NOT_SET and application.volunteer:
        name = application.volunteer.name or application.volunteer.login
    return f"Заявка #{application.id}" if name == NOT_SET else name
