"""Разбор запросов архива, общий для заявок в команды и в наборы."""
from rest_framework.exceptions import ValidationError


def parse_bulk_archive(data):
    """Тело {"ids": [1, 2], "is_archived": true} → (ids, is_archived)."""
    ids, is_archived = data.get("ids"), data.get("is_archived")
    if not isinstance(is_archived, bool):
        raise ValidationError({"error": "Передайте is_archived: true или false"})
    if not isinstance(ids, list) or not ids or not all(type(i) is int for i in ids):
        raise ValidationError({"error": "Передайте ids: список номеров заявок"})
    return ids, is_archived
