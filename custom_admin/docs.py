"""
Документация для администраторов сайта: страницы внутри админки по адресу /admin/docs/.

Страницы лежат в custom_admin/templates/custom_admin/docs/<slug>.html.
Чтобы добавить страницу: создайте шаблон и допишите её в PAGES.
"""
from django.contrib.admin.views.decorators import staff_member_required
from django.http import Http404
from django.shortcuts import render

# (slug, заголовок, иконка Font Awesome, только для администраторов сервера)
SECTIONS = [
    ("Работа с сайтом", [
        ("index", "С чего начать", "fas fa-home", False),
        ("roles", "Роли и доступы", "fas fa-user-shield", False),
        ("volunteers", "Волонтёры и баллы", "fas fa-user-graduate", False),
        ("recruitment", "Наборы волонтёров", "fas fa-clipboard-list", False),
        ("commands", "Команды и мини-команды", "fas fa-rocket", False),
        ("content", "Контент сайта", "fas fa-globe", False),
        ("settings", "Настройки, журнал, ИИ-чат", "fas fa-sliders-h", False),
        ("panels", "Панели и кабинеты", "fas fa-columns", False),
        ("bot", "Telegram-бот", "fab fa-telegram", False),
    ]),
    ("Сервер", [
        ("server", "Сервер и обновление", "fas fa-server", True),
        ("monitoring", "Мониторинг в Telegram", "fas fa-heartbeat", True),
        ("backups", "Бэкапы и восстановление", "fas fa-database", True),
        ("troubleshooting", "Если что-то сломалось", "fas fa-first-aid", True),
    ]),
]

PAGES = {slug: (title, icon, admin_only) for _, pages in SECTIONS for slug, title, icon, admin_only in pages}
ORDER = [slug for _, pages in SECTIONS for slug, *_ in pages]


def is_site_admin(user):
    return user.is_superuser or getattr(user, "role", "") in ("admin", "president")


@staff_member_required
def docs_page(request, slug="index"):
    if slug not in PAGES:
        raise Http404("Нет такой страницы документации")
    title, icon, admin_only = PAGES[slug]
    can_see_server = is_site_admin(request.user)

    visible = [s for s in ORDER if can_see_server or not PAGES[s][2]]
    idx = visible.index(slug) if slug in visible else None
    prev_slug = visible[idx - 1] if idx else None
    next_slug = visible[idx + 1] if idx is not None and idx + 1 < len(visible) else None

    sections = [
        (name, [(s, t, i) for s, t, i, only in pages if can_see_server or not only])
        for name, pages in SECTIONS
    ]
    context = {
        "title": f"Документация: {title}",
        "doc_title": title,
        "doc_icon": icon,
        "slug": slug,
        "sections": [(n, p) for n, p in sections if p],
        "forbidden": admin_only and not can_see_server,
        "prev": (prev_slug, PAGES[prev_slug][0]) if prev_slug else None,
        "next": (next_slug, PAGES[next_slug][0]) if next_slug else None,
        "page_template": f"custom_admin/docs/{slug}.html",
    }
    return render(request, "custom_admin/docs/base.html", context)
