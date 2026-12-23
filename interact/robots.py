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


def robots_txt(request):
    lines = ["User-agent: *"]
    lines += [f"Disallow: {path}" for path in DISALLOWED]
    lines += ["", f"Sitemap: {settings.SITE_URL}/sitemap.xml", ""]
    return HttpResponse("\n".join(lines), content_type="text/plain; charset=utf-8")
