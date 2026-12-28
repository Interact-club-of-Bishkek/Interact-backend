from django.conf import settings
from django.http import HttpResponse

# /api/ не закрываем: страницы подгружают оттуда проекты, и без него
# поисковик увидит их пустыми.
DISALLOWED = (
    "/admin/",
    "/swagger",
    "/redoc/",
    "/cabinet/",
    "/curator-panel/",
    "/board-appl/",
    "/bailiff-panel/",
    "/bailiff-base-panel/",
    "/equity-panel/",
)

# Служебные адреса, которым не место в поиске. Закрываем их заголовком, а не в robots.txt:
# данные из /api/ нужны поисковику, чтобы собрать страницу, а noindex он видит, только если адрес открыт.
NOINDEX = (
    "/api/",
    "/commands/",
    "/commands-applications/",
    "/login/",
    "/book/",
    "/join-commands/",
    "/president-panel/",
)


class NoIndexMiddleware:
    """Просит поисковики не показывать служебные адреса в результатах."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if request.path.startswith(NOINDEX):
            response.headers.setdefault("X-Robots-Tag", "noindex")
        return response


def robots_txt(request):
    lines = ["User-agent: *"]
    lines += [f"Disallow: {path}" for path in DISALLOWED]
    lines += ["", f"Sitemap: {settings.SITE_URL}/sitemap.xml", ""]
    return HttpResponse("\n".join(lines), content_type="text/plain; charset=utf-8")
