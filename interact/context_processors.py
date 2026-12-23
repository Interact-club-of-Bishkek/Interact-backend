from django.conf import settings


def site_url(request):
    """Основной адрес сайта для canonical и Open Graph (одинаковый на всех поддоменах)."""
    return {"SITE_URL": settings.SITE_URL}
