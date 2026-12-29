"""
Журнал изменений: кто, когда и что поменял (было → стало).

Как работает:
- AuditMiddleware запоминает текущий запрос, чтобы знать, кто вносит изменения
  (и сотрудник в админке, и волонтёр на сайте через API).
- Сигналы pre_save/post_save/post_delete/m2m_changed сравнивают объект до и после
  и пишут запись ActionLog с изменёнными полями.
- Массовые QuerySet.update() сигналов не вызывают, поэтому в коде вместо них
  используется audited_update().

Записываются только изменения из веб-запросов. Команды manage.py (например,
recalc_points) и миграции в журнал не попадают.
"""
import json
import logging
import threading
from contextlib import contextmanager

from django.apps import apps
from django.db import models
from django.db.models.signals import m2m_changed, post_delete, post_save, pre_save
from django.utils import timezone

logger = logging.getLogger(__name__)
_local = threading.local()

TRACKED_APPS = {"users", "commands", "directions", "projects", "teatre", "meetings", "challenges", "sponsors",
                "applications_archive", "cash"}
# Переписка с ИИ-чатом — не изменения данных, а поток сообщений
EXCLUDED_MODELS = {"users.chatsession", "users.chatmessage",
                   # История отметок по спонсорам хранится сама, вердикт и так виден в журнале
                   "sponsors.sponsortracking", "sponsors.sponsorcheckin",
                   # Служебная запись, создаётся сама вместе с проектом мини-команды
                   "sponsors.projectowner"}
# Служебные поля, которые меняются сами и только засоряют журнал
IGNORED_FIELDS = {"last_login", "reminded_on"}
# Значения не показываем, только факт изменения
MASKED_FIELDS = {"password", "visible_password"}
MASK = "••••••"


# ---------- текущий запрос ----------

class AuditMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        _local.request = request
        _local.entries = {}
        try:
            return self.get_response(request)
        finally:
            _local.request = None
            _local.entries = {}


def _current_request():
    return getattr(_local, "request", None)


@contextmanager
def audit_request(request):
    """Для тестов и редких мест вне middleware."""
    prev_req, prev_entries = getattr(_local, "request", None), getattr(_local, "entries", {})
    _local.request, _local.entries = request, {}
    try:
        yield
    finally:
        _local.request, _local.entries = prev_req, prev_entries


def _actor(request):
    user = getattr(request, "user", None)
    if user is not None and getattr(user, "is_authenticated", False):
        return user
    return None


# ---------- какие модели и как показывать значения ----------

def is_tracked(model):
    opts = model._meta
    if opts.abstract:
        return False
    key = f"{opts.app_label}.{opts.model_name}"
    return opts.app_label in TRACKED_APPS and key not in EXCLUDED_MODELS


def _tracked_fields(model):
    for field in model._meta.concrete_fields:
        if field.primary_key or field.name in IGNORED_FIELDS:
            continue
        if getattr(field, "auto_now", False):
            continue
        yield field


def format_value(field, obj):
    """Человекочитаемое значение поля для журнала."""
    if field.name in MASKED_FIELDS:
        raw = getattr(obj, field.attname, None)
        return MASK if raw else ""
    if field.is_relation:
        rel_id = getattr(obj, field.attname, None)
        if rel_id is None:
            return ""
        try:
            related = getattr(obj, field.name)
            return f"{related} (#{rel_id})"
        except Exception:
            return f"#{rel_id}"
    value = getattr(obj, field.attname, None)
    if value is None:
        return ""
    if field.choices:
        label = dict(field.flatchoices).get(value, value)
        return str(label)
    if isinstance(field, models.BooleanField):
        return "Да" if value else "Нет"
    if isinstance(field, models.FileField):
        return getattr(value, "name", "") or ""
    if isinstance(field, models.JSONField):
        return json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True)
    if isinstance(field, models.DateTimeField):
        try:
            return timezone.localtime(value).strftime("%d.%m.%Y %H:%M")
        except Exception:
            return str(value)
    return str(value)


def snapshot(obj):
    return {f.name: (str(f.verbose_name), format_value(f, obj)) for f in _tracked_fields(type(obj))}


# ---------- запись в журнал ----------

def _record(instance, action, changes, model=None):
    """changes: {поле: {"label": ..., "old": ..., "new": ...}}"""
    request = _current_request()
    if request is None or not changes:
        return
    from logs.models import ActionLog

    model = model or type(instance)
    opts = model._meta
    actor = _actor(request)
    entries = getattr(_local, "entries", {})
    try:
        existing = entries.get((opts.label_lower, instance.pk))
        if existing is not None and existing.action in ("create", "update") and action == "update":
            # Объект уже менялся в этом запросе (например, сохранение в админке + список направлений):
            # склеиваем в одну запись, «было» берём самое раннее.
            merged = existing.get_changes()
            for name, change in changes.items():
                if name in merged:
                    merged[name]["new"] = change["new"]
                    if merged[name]["old"] == merged[name]["new"] and existing.action == "update":
                        del merged[name]
                else:
                    merged[name] = change
            existing.changes = json.dumps(merged, ensure_ascii=False)
            existing.object_repr = str(instance)[:255]
            existing.save(update_fields=["changes", "object_repr"])
            return
        entry = ActionLog.objects.create(
            user=actor,
            user_repr=(str(actor) if actor else "Гость")[:255],
            action=action,
            model_name=str(opts.verbose_name)[:255],
            model_label=opts.label_lower,
            object_id=instance.pk if isinstance(instance.pk, int) else None,
            object_repr=str(instance)[:255],
            source="admin" if request.path.startswith("/admin/") else "site",
            path=request.path[:255],
            changes=json.dumps(changes, ensure_ascii=False),
        )
        entries[(opts.label_lower, instance.pk)] = entry
        _local.entries = entries
    except Exception:  # журнал не должен ломать сохранение данных
        logger.exception("Не удалось записать изменение в журнал")


def _diff(old, new):
    changes = {}
    for name, (label, new_value) in new.items():
        old_value = old.get(name, (label, ""))[1]
        if old_value != new_value:
            changes[name] = {"label": label, "old": old_value, "new": new_value}
    return changes


def _on_pre_save(sender, instance, raw=False, **kwargs):
    if raw or _current_request() is None or not is_tracked(sender) or instance.pk is None:
        return
    try:
        old = sender._base_manager.filter(pk=instance.pk).first()
        instance._audit_old = snapshot(old) if old is not None else None
    except Exception:
        instance._audit_old = None


def _on_post_save(sender, instance, created, raw=False, update_fields=None, **kwargs):
    if raw or _current_request() is None or not is_tracked(sender):
        return
    new = snapshot(instance)
    old = getattr(instance, "_audit_old", None)
    instance._audit_old = None
    if created or old is None:
        changes = {n: {"label": l, "old": "", "new": v} for n, (l, v) in new.items() if v != ""}
        _record(instance, "create", changes)
    else:
        if update_fields:
            new = {k: v for k, v in new.items() if k in update_fields}
        _record(instance, "update", _diff(old, new))


def _on_post_delete(sender, instance, **kwargs):
    if _current_request() is None or not is_tracked(sender):
        return
    old = snapshot(instance)
    changes = {n: {"label": l, "old": v, "new": ""} for n, (l, v) in old.items() if v != ""}
    _record(instance, "delete", changes or {"id": {"label": "ID", "old": str(instance.pk), "new": ""}})


def _m2m_field(instance, through):
    for field in instance._meta.many_to_many:
        if field.remote_field.through is through:
            return field
    return None


def _m2m_names(instance, field):
    return ", ".join(sorted(str(o) for o in getattr(instance, field.name).all()))


def _on_m2m_changed(sender, instance, action, reverse, **kwargs):
    if reverse or _current_request() is None or not is_tracked(type(instance)):
        return
    field = _m2m_field(instance, sender)
    if field is None:
        return
    store = instance.__dict__.setdefault("_audit_m2m", {})
    try:
        if action in ("pre_add", "pre_remove", "pre_clear"):
            store.setdefault(field.name, _m2m_names(instance, field))
        elif action in ("post_add", "post_remove", "post_clear"):
            old = store.pop(field.name, None)
            new = _m2m_names(instance, field)
            if old is not None and old != new:
                _record(instance, "update",
                        {field.name: {"label": str(field.verbose_name), "old": old, "new": new}})
    except Exception:
        logger.exception("Не удалось записать изменение связи в журнал")


def audited_update(queryset, **values):
    """QuerySet.update() с записью в журнал по каждому объекту."""
    if _current_request() is None or not is_tracked(queryset.model):
        return queryset.update(**values)
    objects = list(queryset)
    before = {obj.pk: snapshot(obj) for obj in objects}
    count = queryset.model._base_manager.filter(pk__in=list(before)).update(**values)
    for obj in queryset.model._base_manager.filter(pk__in=list(before)):
        new = {k: v for k, v in snapshot(obj).items() if k in values or
               queryset.model._meta.get_field(k).attname in values}
        _record(obj, "update", _diff(before[obj.pk], new))
    return count


def connect():
    pre_save.connect(_on_pre_save, dispatch_uid="audit_pre_save")
    post_save.connect(_on_post_save, dispatch_uid="audit_post_save")
    post_delete.connect(_on_post_delete, dispatch_uid="audit_post_delete")
    m2m_changed.connect(_on_m2m_changed, dispatch_uid="audit_m2m")
