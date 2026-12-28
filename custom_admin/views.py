import json
from decimal import Decimal, InvalidOperation

from django.http import JsonResponse
from django.views.generic import TemplateView
from django.contrib.auth.mixins import UserPassesTestMixin
from django.views.decorators.http import require_POST
from django.contrib.auth.decorators import user_passes_test
from django.shortcuts import get_object_or_404
from django.db.models import Count, Q

from projects.models import Project
from users.recruitment import name_and_phone
from users.models import ActivitySubmission, ActivityTask, AppSettings, RecruitmentApplication, Volunteer


def is_admin_or_curator(user):
    if not user.is_authenticated:
        return False
    return user.is_superuser or user.is_staff or getattr(user, 'role', '') in ['admin', 'curator']


class AdminDashboardView(UserPassesTestMixin, TemplateView):
    template_name = 'volunteers/admin_panel.html'
    login_url = '/admin/login/' 

    def test_func(self):
        return is_admin_or_curator(self.request.user)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        
        # 1. Проекты
        context['projects'] = Project.objects.all().order_by('-time_start')
        
        # 2. Волонтеры
        context['volunteers'] = Volunteer.objects.filter(is_active=True).prefetch_related('direction').annotate(
            yc_count=Count('yellow_cards', distinct=True)
        ).order_by('-point')
        
        # 3. 🔥 ИСПРАВЛЕНО: Новые заявки в волонтеры (статус 'pending')
        pending_apps = RecruitmentApplication.objects.filter(status='pending', is_archived=False)
        context['pending_apps'] = [
            (app, *name_and_phone(app)) for app in pending_apps.prefetch_related('recruitment__questions')
        ]
        
        # 4. Отчеты по заданиям
        submissions_qs = ActivitySubmission.objects.filter(status='pending').select_related('volunteer', 'task', 'task__command')
        if not (user.is_superuser or getattr(user, 'role', '') == 'admin'):
            submissions_qs = submissions_qs.filter(
                Q(task__command__leader=user) | 
                Q(volunteer__direction__responsible=user)
            ).distinct()
        context['pending_submissions'] = submissions_qs
        
        # 5. Настройки системы
        context['app_settings'] = AppSettings.get_settings()
        
        return context


# --- AJAX API ЕНДПОИНТЫ ---

@require_POST
@user_passes_test(is_admin_or_curator)
def toggle_settings(request):
    data = json.loads(request.body)
    setting_type = data.get('type')
    value = data.get('value')
    
    settings = AppSettings.get_settings()
    if setting_type == 'registration': settings.is_registration_open = value
    elif setting_type == 'direction': settings.is_direction_selection_open = value
    elif setting_type == 'points': settings.is_points_submission_open = value
    settings.save()
    if setting_type == 'points':
        from points_window.services import clear_past_deadlines
        clear_past_deadlines(settings)
    
    return JsonResponse({"status": "success"})


@require_POST
@user_passes_test(is_admin_or_curator)
def handle_application(request):
    data = json.loads(request.body)
    app_id = data.get('id')
    action = data.get('action')
    
    # 🔥 ИСПРАВЛЕНО: Используем новую модель заявок
    application = get_object_or_404(RecruitmentApplication, id=app_id)
    if action == 'accept': application.status = 'accepted'
    elif action == 'reject': application.status = 'rejected'
    application.save()
    
    return JsonResponse({"status": "success", "new_status": application.status})


@require_POST
@user_passes_test(is_admin_or_curator)
def handle_submission(request):
    data = json.loads(request.body)
    sub_id = data.get('id')
    action = data.get('action')
    
    from points_window.services import REVIEW_CLOSED_MSG, review_blocked_for
    if review_blocked_for(request.user):
        return JsonResponse({"error": REVIEW_CLOSED_MSG}, status=403)

    submission = get_object_or_404(ActivitySubmission, id=sub_id)
    if action == 'approve':
        submission.status = 'approved'
    elif action == 'reject':
        submission.status = 'rejected'
    submission.save() 
    
    return JsonResponse({"status": "success", "new_status": submission.status})


@require_POST
@user_passes_test(is_admin_or_curator)
def update_volunteer_points(request):
    data = json.loads(request.body)
    vol_id = data.get('id')
    try:
        points_to_add = Decimal(str(data.get('points', 0)))
    except (InvalidOperation, ValueError):
        return JsonResponse({"error": "Некорректное число баллов"}, status=400)

    volunteer = get_object_or_404(Volunteer, id=vol_id)

    # Раньше баллы прибавлялись прямо к Volunteer.point и пропадали при следующем
    # пересчёте. Теперь это принятый отчёт-корректировка, и он входит в сумму.
    task, _ = ActivityTask.objects.get_or_create(
        title="✍️ Ручная корректировка баллов",
        defaults={'points': 0, 'is_flexible': True},
    )
    ActivitySubmission.objects.create(
        volunteer=volunteer,
        task=task,
        status='approved',
        points_awarded=points_to_add,
        description=f"Корректировка администратором {request.user}",
    )

    volunteer.refresh_from_db(fields=['point'])
    return JsonResponse({"status": "success", "new_points": volunteer.point})