"""Настройки для запуска тестов: SQLite в памяти, без Postgres и внешних сервисов.

Запуск: python manage.py test --settings=interact.settings_test
"""
import os

os.environ.setdefault("SECRET_KEY", "test-secret-key")

from .settings import *  # noqa: E402,F401,F403
from .settings import INSTALLED_APPS  # noqa: E402

SECRET_KEY = os.environ["SECRET_KEY"]

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": ":memory:",
    }
}

# Миграции users и commands пока не лежат в репозитории, поэтому в тестах
# схема создаётся прямо из моделей.
MIGRATION_MODULES = {app.split(".")[-1]: None for app in INSTALLED_APPS}

PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]

VAPID_PRIVATE_KEY = ""

STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.InMemoryStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}

CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
