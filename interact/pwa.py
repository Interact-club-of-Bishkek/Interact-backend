"""Сайт как приложение на телефоне (PWA): манифест, service worker и страница «нет сети».

Приложение только для волонтёров и кураторов: манифест подключён лишь на страницах их кабинетов,
поэтому на публичных страницах браузер установку не предлагает.
"""
import hashlib

from django.conf import settings
from django.http import JsonResponse
from django.shortcuts import render
from django.templatetags.static import static
from django.views.decorators.cache import never_cache

from .newyear import is_new_year

THEME_COLOR = "#050505"

# Версия считается по содержимому файлов: поменялся файл — телефоны сами подтянут новый.
_VERSIONED_FILES = (
    "static/js/auth.js", "static/js/meetings.js", "static/js/notifications.js", "static/js/stats.js",
    "static/js/feedback.js", "static/js/team-board.js", "static/js/sponsors.js", "static/js/motivation.js", "static/js/attendance.js",
    "static/js/cash.js", "static/js/photos.js", "static/js/leaving.js", "static/js/year.js", "static/js/pwa.js", "static/js/push.js",
    "templates/pwa/sw.js", "templates/pwa/offline.html",
)
PWA_VERSION = hashlib.sha256(
    b"".join((settings.BASE_DIR / name).read_bytes() for name in _VERSIONED_FILES)
).hexdigest()[:10]


def icons_dir():
    """Папка с иконками: в декабре и январе новогодние, с 1 февраля сами возвращаются обычные."""
    return "img/pwa/newyear" if is_new_year() else "img/pwa"


def pwa_context(request):
    return {"PWA_VERSION": PWA_VERSION, "PWA_THEME_COLOR": THEME_COLOR, "PWA_ICONS": static(icons_dir())}


def _icon(name, size, purpose):
    return {"src": static(f"{icons_dir()}/{name}"), "sizes": f"{size}x{size}", "type": "image/png", "purpose": purpose}


def manifest(request):
    return JsonResponse(
        {
            "id": "/",
            "name": "Interact Club of Bishkek",
            "short_name": "Interact",
            "description": "Кабинет волонтёра: задания, баллы и проекты клуба",
            "lang": "ru",
            # /login/ сам отправляет вошедшего в его кабинет по роли
            "start_url": "/login/?source=pwa",
            "scope": "/",
            "display": "standalone",
            "background_color": THEME_COLOR,
            "theme_color": THEME_COLOR,
            "icons": [
                _icon("icon-192.png", 192, "any"),
                _icon("icon-512.png", 512, "any"),
                _icon("icon-maskable-512.png", 512, "maskable"),
            ],
            # Меню при долгом нажатии на иконку
            "shortcuts": [{"name": "Проекты", "url": "/projects/"}],
        },
        content_type="application/manifest+json",
        json_dumps_params={"ensure_ascii": False},
    )


@never_cache  # иначе Cloudflare закэширует .js и обновления не дойдут до телефонов
def service_worker(request):
    return render(request, "pwa/sw.js", content_type="text/javascript; charset=utf-8")


def offline_page(request):
    return render(request, "pwa/offline.html")
