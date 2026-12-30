# urls.py (ГЛАВНЫЙ)
from django.contrib import admin
from django.urls import path, include, re_path
from django.conf import settings
from django.conf.urls.static import static

from rest_framework.routers import DefaultRouter
from rest_framework import permissions
from drf_yasg.views import get_schema_view
from drf_yasg import openapi
from rest_framework_simplejwt.views import TokenRefreshView
from django.contrib.sitemaps.views import sitemap
from .pwa import manifest, offline_page, service_worker
from .robots import robots_txt
from .sitemaps import ProjectSitemap, StaticViewSitemap # Импортируем наш класс из файла sitemaps.py
# Импорты только для роутера
from users.views import VolunteerViewSet
from logs.views import admin_changes_view, logs_view
from directions.views import VolunteerDirectionViewSet, ProjectDirectionViewSet

# ------------------ Swagger Setup ------------------
schema_view = get_schema_view(
    openapi.Info(
        title="Interact Club API",
        default_version='v1',
        description="Документация API для фронтенда",
        contact=openapi.Contact(email="admin@interact.kg"),
    ),
    public=True,
    permission_classes=(permissions.AllowAny,),
)

# ------------------ Router Setup ------------------
# ViewSets остаются здесь, так как они формируют REST структуру
router = DefaultRouter()
router.register(r'volunteer', VolunteerViewSet)
router.register(r'volunteer-directions', VolunteerDirectionViewSet, basename='volunteer-directions')
router.register(r'project-directions', ProjectDirectionViewSet, basename='project-directions')

sitemaps = {
    'static': StaticViewSitemap,
    'projects': ProjectSitemap, # Подключили проекты
}

# ------------------ Main URL Patterns ------------------
# ------------------ Main URL Patterns ------------------
urlpatterns = [
    # Документация для администраторов (до admin/, иначе адрес перехватит админка)
    path('admin/docs/', include('custom_admin.docs_urls')),
    path('admin/logs/', logs_view, name='system_logs'),  # журнал изменений, только суперпользователь
    path('admin/admin-changes/', admin_changes_view, name='admin_changes'),  # изменения в админке, все сотрудники
    path('admin/', admin.site.urls),
    
    # 🔥 ПЕРЕНОСИМ SITEMAP СЮДА, НА САМЫЙ ВЕРХ!
    path('sitemap.xml', sitemap, {'sitemaps': sitemaps}, name='django.contrib.sitemaps.views.sitemap'),

    path('robots.txt', robots_txt, name='robots-txt'),

    # Приложение на телефон (PWA). sw.js обязан лежать в корне, иначе он не увидит остальные страницы.
    path('manifest.webmanifest', manifest, name='pwa-manifest'),
    path('sw.js', service_worker, name='pwa-sw'),
    path('offline/', offline_page, name='pwa-offline'),

    # Продление входа: кабинеты обращаются сюда сами, когда суточный токен истёк (static/js/auth.js)
    path('api/token/refresh/', TokenRefreshView.as_view(), name='token-refresh'),

    # Подключаем роутер (ViewSet'ы)
    path('api/', include(router.urls)),

    # Подключаем urls из приложений
    path('', include('users.urls')),      # Auth, Profile, Board, Bot
    path('', include('projects.urls')),   # Main page, Projects API
    path('', include('teatre.urls')),     # Booking
    path('', include('logs.urls')),       # Logs
    path('', include('commands.urls')),   # Commands
    path('', include('custom_admin.urls')),   # admin
    path('', include('password_reset.urls')),  # Сброс пароля по почте
    path('', include('notifications.urls')),   # Push-уведомления
    path('', include('meetings.urls')),        # Собрания
    path('', include('feedback.urls')),           # Жалобы и идеи
    path('', include('challenges.urls')),      # Челленджи клуба
    path('', include('sponsors.urls')),        # Мини-команды и база спонсоров
    path('', include('teamtasks.urls')),       # Доска задач мини-команд
    path('', include('cash.urls')),            # Касса проектов
    path('', include('photos.urls')),          # Фотоархив проектов
    path('', include('leaving.urls')),         # Анкеты ухода
    path('', include('stats.urls')),           # Статистика и итоги года

    # ------------------ Swagger ------------------
    re_path(r'^swagger(?P<format>\.json|\.yaml)$', schema_view.without_ui(cache_timeout=0), name='schema-json'),
    path('swagger/', schema_view.with_ui('swagger', cache_timeout=0), name='schema-swagger-ui'),
    path('redoc/', schema_view.with_ui('redoc', cache_timeout=0), name='schema-redoc'),

] + static(settings.STATIC_URL, document_root=settings.STATIC_ROOT) \
  + static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)

handler404 = 'projects.views.custom_page_not_found'