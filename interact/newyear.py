"""Новогодний режим: снег на сайте и праздничная иконка приложения. Включается и выключается сам по дате."""
import hashlib

from django.conf import settings
from django.utils import timezone

SNOW_VERSION = hashlib.sha256((settings.BASE_DIR / "static/js/snow.js").read_bytes()).hexdigest()[:10]


def is_new_year():
    """Декабрь и январь."""
    return timezone.localdate().month in (12, 1)


def new_year_context(request):
    return {"NEW_YEAR": is_new_year(), "SNOW_VERSION": SNOW_VERSION}
