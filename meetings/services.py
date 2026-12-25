"""Собрания для журнала посещаемости."""
from django.db.models import Q
from django.utils import timezone

from .models import Meeting


def held_in(direction_id, year, month):
    """Собрания направления и всего клуба за месяц, которые уже были или идут сегодня. {дата: [собрания]}"""
    meetings = Meeting.objects.filter(
        Q(direction=direction_id) | Q(direction=None), is_cancelled=False, starts_at__year=year, starts_at__month=month,
    ).prefetch_related("responses")
    result = {}
    for meeting in meetings:
        day = timezone.localdate(meeting.starts_at)
        if day <= timezone.localdate():
            result.setdefault(day, []).append(meeting)
    return result
