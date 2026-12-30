from django.conf import settings
from django.contrib.sitemaps import Sitemap
from django.urls import reverse
from projects.models import Project # Убедись, что импорт правильный (точка означает текущую папку)

class SiteSitemap(Sitemap):
    """Берёт домен из настроек: в таблице django_site на проде стоит example.com."""
    protocol = 'https'

    def get_domain(self, site=None):
        return settings.SITE_DOMAIN


class StaticViewSitemap(SiteSitemap):
    priority = 1.0
    changefreq = 'weekly'

    def items(self):
        return [
            'main', 
            'about-html', 
            'donate-html', 
            'volunteer-html', 
            'sponsorship-html', 
            'projects-list-html',
            'photos-html',
        ]

    def location(self, item):
        return reverse(item)

# 🔥 КЛАСС ДЛЯ ПРОЕКТОВ:
class ProjectSitemap(SiteSitemap):
    changefreq = 'weekly'
    priority = 0.8

    def items(self):
        # Прошедшие проекты тоже отдаём: их страницы открыты и рассказывают о работе клуба
        return Project.objects.filter(is_published=True).exclude(slug='').order_by('-created_at')

    def lastmod(self, obj):
        return obj.updated_at
        
    # ДОБАВЛЯЕМ ЭТОТ МЕТОД:
    def location(self, obj):
        # Берем имя пути из твоего urls.py и передаем slug проекта
        return reverse('project-details-html', kwargs={'slug': obj.slug})