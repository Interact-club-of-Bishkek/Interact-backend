from django.urls import path, include
from rest_framework.routers import DefaultRouter
from users.president_views import (
    PresidentSettingsView, PresidentVolunteerListView, PresidentVolunteerUpdateView,
)
from users.views import (
    ActiveRecruitmentView, DeductPointsView, RecruitmentApplicationArchiveView, RecruitmentApplicationBulkArchiveView, RecruitmentApplicationListCreateView, RecruitmentApplicationUpdateStatusView, Stage3TablePDFView, VolunteerLoginView, VolunteerRegisterView, VolunteerProfileView,
    VolunteerActivityViewSet, DiscoveryListView, CuratorSubmissionViewSet,
    VolunteerViewSet,
    CuratorPanelView, VolunteerCabinetView, LoginPageView, VolunteerBoardView,
    VolunteerListView,
    AttendanceViewSet,  # API для отметок
    BailiffPanelView,    # HTML страница
    EquityViewSet, 
    EquityPanelView,
    get_app_settings,
    
    # --- НОВЫЕ ИМПОРТЫ ДЛЯ ПРИСТАВА БАЗ ---
    BailiffBasePanelView,
    generate_auto_distribution,
    apply_distribution,
    volunteer_direction_preferences,
    ai_pdf_chat,
    AcceptedVolunteersPDFView,
    Stage3SimpleListPDFView,
)

router = DefaultRouter()

# Роутер генерирует ссылки:
# /api/volunteers/
# /api/applications/
# /api/activities/
# /api/curator/submissions/
# /api/attendance/  
# /api/equity/
router.register(r'volunteers', VolunteerViewSet, basename='volunteer')
router.register(r'activities', VolunteerActivityViewSet, basename='vol-activity')
router.register(r'curator/submissions', CuratorSubmissionViewSet, basename='cur-submission')
router.register(r'attendance', AttendanceViewSet, basename='attendance')
router.register(r'equity', EquityViewSet, basename='equity')


urlpatterns = [
    # --- API Эндпоинты ---
    path('api/login/', VolunteerLoginView.as_view(), name='login'),
    path('api/register/', VolunteerRegisterView.as_view(), name='register'),
    path('api/profile/', VolunteerProfileView.as_view(), name='profile'),
    path('api/discovery/', DiscoveryListView.as_view(), name='discovery'),
    
    path('api/list/', VolunteerListView.as_view(), name='volunteer-list'),

    # Канбан-доска

\
    
    # --- PDF Генерация ---
    
    # --- НОВЫЕ API ДЛЯ РАСПРЕДЕЛЕНИЯ (Пристав Баз) ---
    path('api/generate_distribution/', generate_auto_distribution, name='generate_distribution'),
    path('api/apply_distribution/', apply_distribution, name='apply_distribution'),
    
    # Эндпоинт для отправки 3-х желаемых направлений (чтобы не конфликтовал с router.applications)
    path('api/preferences/', volunteer_direction_preferences, name='direction_preferences'),

    # --- Подключение Роутера ---
    path('api/', include(router.urls)),
    path('api/settings/', get_app_settings, name='api_settings'),
    
    # --- HTML Страницы ---
    path('login/', LoginPageView.as_view(), name='login-page'),
    path('cabinet/', VolunteerCabinetView.as_view(), name='cabinet'),
    path('curator-panel/', CuratorPanelView.as_view(), name='curator-panel'),
    path('board-appl/', VolunteerBoardView.as_view(), name='board'),
    path('api/curator/penalty/', DeductPointsView.as_view(), name='deduct-points'),
    
    # Панели
    path('bailiff-panel/', BailiffPanelView.as_view(), name='bailiff-panel'),
    path('equity-panel/', EquityPanelView.as_view(), name='equity_panel'),
    
    # --- НОВАЯ СТРАНИЦА ПРИСТАВА БАЗ ---
    path('bailiff-base-panel/', BailiffBasePanelView.as_view(), name='bailiff_base_panel'),

    path('api/chat/', ai_pdf_chat, name='ai_pdf_chat'),

    # --- Кабинет президента: рубильники и волонтёры ---
    path('api/president/settings/', PresidentSettingsView.as_view(), name='president-settings'),
    path('api/president/volunteers/', PresidentVolunteerListView.as_view(), name='president-volunteers'),
    path('api/president/volunteers/<int:pk>/', PresidentVolunteerUpdateView.as_view(), name='president-volunteer-update'),


    # --- Заявки новых волонтеров ---
    path('api/recruitments/active/', ActiveRecruitmentView.as_view(), name='recruitment-active'),
    # Отправка заявки
    path('api/recruitments/applications/', RecruitmentApplicationListCreateView.as_view(), name='recruitment-apply'),
    # Изменение статуса заявки админом (accept/reject)
    path('api/recruitments/applications/<int:pk>/status/', RecruitmentApplicationUpdateStatusView.as_view(), name='application-status'),
    path('api/applications/<int:pk>/status/', RecruitmentApplicationUpdateStatusView.as_view(), name='application-update-status'),
    # Архив: отправить и вернуть
    path('api/applications/<int:pk>/archive/', RecruitmentApplicationArchiveView.as_view(), name='application-archive'),
    path('api/applications/archive/', RecruitmentApplicationBulkArchiveView.as_view(), name='application-bulk-archive'),
    
    # Скачивание PDF
    path('api/applications/download-schedule-pdf/', AcceptedVolunteersPDFView.as_view(), name='download-schedule-pdf'),
    path('api/applications/download-stage3-table/', Stage3TablePDFView.as_view(), name='download-stage3-table'),
    
    # 3 этап (Простой список)
    path('api/applications/download-stage3-list/', Stage3SimpleListPDFView.as_view(), name='download-stage3-list'),

    path('api/applications/', RecruitmentApplicationListCreateView.as_view(), name='application-list-create'),
]
