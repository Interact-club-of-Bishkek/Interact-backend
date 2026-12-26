from logs.audit import audited_update
from notifications.services import notify_points_awarded
from sponsors.models import ExtraRole
from django.db.models import Q, TextField
from django.db.models.functions import Cast
from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied
from django.utils.html import format_html
from django.urls import reverse
from .models import (
    ChatSession, ChatMessage, RecruitmentQuestion, Volunteer, 
    ActivityTask, ActivitySubmission,
    Attendance, YellowCard, AppSettings, MiniTeam, MiniTeamMembership, SponsorTask,
    Recruitment, RecruitmentApplication, RecruitmentAttachment, recalc_points_for
)

from django.utils.safestring import mark_safe

# --- НАСТРОЙКИ ШАПКИ АДМИНКИ ---
admin.site.site_header = "Управление Волонтерами"
admin.site.site_title = "Admin Panel"
admin.site.index_title = "Добро пожаловать в CRM"

@admin.register(AppSettings)
class AppSettingsAdmin(admin.ModelAdmin):
    # Выводим все четыре рубильника в список
    list_display = (
        '__str__', 
        'is_registration_open', 
        'is_direction_selection_open', 
        'is_points_submission_open',
        'is_modal_menu_open' # <-- Добавлено новое поле
    )
    
    # Делаем их редактируемыми без захода внутрь записи
    list_editable = (
        'is_registration_open', 
        'is_direction_selection_open', 
        'is_points_submission_open',
        'is_modal_menu_open' # <-- Добавлено новое поле
    )

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        if "is_points_submission_open" in form.changed_data:
            from points_window.services import clear_past_deadlines
            clear_past_deadlines(obj)

    def has_add_permission(self, request):
        if self.model.objects.exists():
            return False
        return super().has_add_permission(request)

    def has_delete_permission(self, request, obj=None):
        return False
    
class ActivitySubmissionInline(admin.TabularInline):
    model = ActivitySubmission
    extra = 0
    verbose_name = "Задание"
    verbose_name_plural = "История выполнения заданий"
    fields = ('task_link', 'status_colored', 'points_awarded', 'description', 'created_at')
    readonly_fields = ('task_link', 'status_colored', 'created_at', 'points_awarded', 'description')
    can_delete = False
    show_change_link = True

    def task_link(self, obj):
        return obj.task.title if obj.task else "-"
    task_link.short_description = "Задание"

    def status_colored(self, obj):
        colors = {'pending': '#f59e0b', 'approved': '#10b981', 'rejected': '#ef4444'}
        return format_html(
            '<span style="color: white; background: {}; padding: 3px 8px; border-radius: 10px; font-weight: bold; font-size: 11px;">{}</span>',
            colors.get(obj.status, '#6b7280'), obj.get_status_display()
        )

class YellowCardInline(admin.TabularInline):
    model = YellowCard
    fk_name = 'volunteer'
    extra = 0
    readonly_fields = ('date_issued', 'issued_by')
    fields = ('reason', 'issued_by', 'date_issued')
    can_delete = True
    classes = ('collapse',)

# --- ADMIN CLASSES ---

@admin.register(Volunteer)
class VolunteerAdmin(admin.ModelAdmin):
    # 1. Добавляем 'get_rank' самым первым в list_display
    list_display = ('get_rank', 'get_avatar', 'name_display', 'display_password', 'role_badge', 'point_display', 'is_active_icon')
    list_display_links = ('get_avatar', 'name_display')
    list_filter = ('role', 'is_active', 'direction')
    search_fields = ('name', 'login', 'phone_number', 'email')
    actions = ['deactivate_selected', 'activate_selected']

    # Волонтёров не удаляем: вместе с ними пропали бы отчёты, баллы и история.
    # Вместо удаления — «Отключить» (is_active=False). Удалять насовсем может только суперпользователь.
    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser

    @admin.action(description="🚫 Отключить (сделать неактивными)")
    def deactivate_selected(self, request, queryset):
        count = audited_update(queryset.exclude(pk=request.user.pk), is_active=False)
        self.message_user(request, f"Отключено волонтёров: {count}. Данные и баллы сохранены.")

    @admin.action(description="✅ Включить (сделать активными)")
    def activate_selected(self, request, queryset):
        count = audited_update(queryset, is_active=True)
        self.message_user(request, f"Включено волонтёров: {count}.")
    filter_horizontal = ('direction', 'groups', 'user_permissions')
    inlines = [YellowCardInline, ActivitySubmissionInline]
    
    # 2. Метод для вычисления места
    def get_rank(self, obj):
        # Подстраховка: если баллы пустые, считаем как 0
        current_points = obj.point or 0
        
        # Считаем, сколько волонтеров имеют СТРОГО БОЛЬШЕ баллов.
        # Если ни у кого нет больше баллов, запрос вернет 0. Значит 0 + 1 = 1-е место!
        higher_points_count = type(obj).objects.filter(point__gt=current_points).count()
        
        return f"{higher_points_count + 1}"
    
    # 3. Настройки колонки
    get_rank.short_description = 'Место'
    get_rank.admin_order_field = '-point'  # Делает заголовок кликабельным (сразу сортирует по баллам)

    # 🔥 ИСПРАВЛЕНИЕ: Добавляем кастомные методы сюда статично
    readonly_fields = ('last_login', 'get_avatar_large', 'yellow_card_count_display')

    save_on_top = True

    fieldsets = (
        ('👤 Основная информация', {
            'fields': (('image', 'get_avatar_large'), ('name', 'login'), 'phone_number', 'email')
        }),
        ('🔑 Доступ и Роль', {
            'fields': (('role', 'visible_password'), ('is_active', 'is_staff', 'is_superuser')),
        }),
        ('🏆 Геймификация', {
            'fields': ('point', 'direction', 'yellow_card_count_display'),
        }),
        ('⚙️ Техническая информация', {
            'fields': ('last_login', 'groups', 'user_permissions'), 
            'classes': ('collapse',),
        }),
    )

    # 🔥 ФУНКЦИЯ ДЛЯ ВЫВОДА ПАРОЛЯ
    def display_password(self, obj):
        if obj.visible_password:
            return format_html(
                '<code style="background: rgba(214, 51, 132, 0.1); padding: 2px 6px; border-radius: 4px; color: #e83e8c; font-weight: bold; border: 1px solid rgba(214, 51, 132, 0.2);">{}</code>',
                obj.visible_password
            )
        return "—"
    display_password.short_description = "Пароль"

    def get_avatar(self, obj):
        if obj.image:
            return format_html('<img src="{}" style="width: 35px; height: 35px; border-radius: 50%; object-fit: cover;" />', obj.image.url)
        return "👤"

    def get_avatar_large(self, obj):
        if obj.image:
            return format_html('<img src="{}" style="max-height: 200px; border-radius: 10px;" />', obj.image.url)
        return "Нет фото"

    def name_display(self, obj):
        return format_html('<b>{}</b><br><span style="color: #888; font-size: 11px;">@{}</span>', obj.name, obj.login)

    def role_badge(self, obj):
        colors = {'admin': '#7c3aed', 'curator': '#2563eb', 'volunteer': '#059669'}
        return format_html(
            '<span style="background: {}; color: #fff; padding: 2px 6px; border-radius: 4px; font-size: 10px; text-transform: uppercase;">{}</span>',
            colors.get(obj.role, '#6b7280'), obj.get_role_display()
        )

    def point_display(self, obj):
            return format_html('<span style="color: #f59e0b; font-weight: bold;">★ {}</span>', obj.point)
    
    # 🔥 Делаем колонку сортируемой по полю 'point' в БД
    point_display.admin_order_field = 'point' 
    point_display.short_description = 'Баллы' # Заодно даем красивое имя колонке

    def is_active_icon(self, obj):
        return "✅" if obj.is_active else "❌"

    def yellow_card_count_display(self, obj):
        cnt = obj.yellow_cards.count()
        color = "#ef4444" if cnt > 0 else "#10b981"
        return format_html('<span style="color: {}; font-weight: bold; font-size: 14px;">{}</span>', color, cnt)
    
    def get_readonly_fields(self, request, obj=None):
        if obj:
            return self.readonly_fields + ('get_avatar_large', 'yellow_card_count_display')
        return self.readonly_fields

    def save_model(self, request, obj, form, change):
        if not change or 'visible_password' in form.changed_data:
            if obj.visible_password:
                obj.set_password(obj.visible_password)
        if obj.role == 'admin':
            obj.is_staff = True
        super().save_model(request, obj, form, change)


@admin.register(ActivitySubmission)
class ActivitySubmissionAdmin(admin.ModelAdmin):
    list_display = ('volunteer_display', 'task_display', 'status_badge', 'points_awarded', 'created_at')
    list_filter = ('status', 'created_at', 'task', 'task__command')
    search_fields = ('volunteer__name', 'task__title')
    autocomplete_fields = ['volunteer', 'task']
    actions = ['approve_selected', 'reject_selected']

    # 🔥 ВЕРНУЛ ОГРАНИЧЕНИЕ ВИДИМОСТИ ДЛЯ КУРАТОРОВ
    def get_queryset(self, request):
        qs = super().get_queryset(request)
        if request.user.is_superuser or request.user.role == 'admin':
            return qs
        return qs.filter(
            Q(task__command__leader=request.user) | 
            Q(volunteer__direction__responsible=request.user)
        ).distinct()

    def volunteer_display(self, obj):
        return obj.volunteer.name
    
    def task_display(self, obj):
        return obj.task.title

    def status_badge(self, obj):
        colors = {'pending': '#f59e0b', 'approved': '#10b981', 'rejected': '#ef4444'}
        return format_html(
            '<span style="background: {}; color: white; padding: 4px 8px; border-radius: 12px; font-weight: bold;">{}</span>',
            colors.get(obj.status, '#666'), obj.get_status_display()
        )

    def _review_closed(self, request):
        from points_window.services import REVIEW_CLOSED_MSG, review_blocked_for
        if review_blocked_for(request.user):
            self.message_user(request, REVIEW_CLOSED_MSG, level=messages.ERROR)
            return True
        return False

    def save_model(self, request, obj, form, change):
        if change and {"status", "points_awarded"} & set(form.changed_data):
            from points_window.services import REVIEW_CLOSED_MSG, review_blocked_for
            if review_blocked_for(request.user):
                raise PermissionDenied(REVIEW_CLOSED_MSG)
        super().save_model(request, obj, form, change)

    @admin.action(description="✅ Одобрить")
    def approve_selected(self, request, queryset):
        if self._review_closed(request):
            return
        ids = list(queryset.filter(status='pending').values_list('pk', flat=True))
        approved = ActivitySubmission.objects.filter(pk__in=ids)
        volunteer_ids = set(approved.values_list('volunteer_id', flat=True))
        audited_update(approved, status='approved')
        # update() не вызывает save(), поэтому баллы пересчитываем сами
        recalc_points_for(volunteer_ids)
        notify_points_awarded(approved.select_related('task'))

    @admin.action(description="❌ Отклонить")
    def reject_selected(self, request, queryset):
        if self._review_closed(request):
            return
        audited_update(queryset.filter(status='pending'), status='rejected')


@admin.register(ActivityTask)
class ActivityTaskAdmin(admin.ModelAdmin):
    search_fields = ('title',)
    
    # Поля, отображаемые в списке
    list_display = ('order', 'title', 'points', 'visibility_icon', 'submissions_count')
    
    # 🔥 Указываем, что ссылкой будет 'title', а не первое поле ('order')
    list_display_links = ('title',)
    
    # Поля, которые можно редактировать прямо в списке
    list_editable = ('order',) 
    
    autocomplete_fields = ['command']

    def visibility_icon(self, obj):
        if obj.command:
            return format_html('🔒 <small>{}</small>', obj.command.title)
        return format_html('<span style="color: #10b981;">🌍 Общее</span>')
    visibility_icon.short_description = "Видимость"

    def submissions_count(self, obj):
        from django.urls import reverse
        count = ActivitySubmission.objects.filter(task=obj).count()
        url = reverse("admin:users_activitysubmission_changelist") + f"?task__id__exact={obj.id}"
        return format_html('<a href="{}" style="font-weight: bold; color: #3b82f6;">{} ответов</a>', url, count)
    submissions_count.short_description = "Ответы"

@admin.register(Attendance)
class AttendanceAdmin(admin.ModelAdmin):
    list_display = ('volunteer', 'direction', 'status', 'date', 'marked_by')
    autocomplete_fields = ['volunteer', 'direction', 'marked_by']
    date_hierarchy = 'date'


@admin.register(YellowCard)
class YellowCardAdmin(admin.ModelAdmin):
    list_display = ('volunteer', 'reason', 'issued_by', 'date_issued')
    autocomplete_fields = ['volunteer', 'issued_by']


class RecruitmentQuestionInline(admin.StackedInline):
    model = RecruitmentQuestion
    extra = 0  
    fieldsets = (
        (None, {
            'fields': (
                ('order', 'required'),
                'label',
                'field_type',
                'use_directions_list', # 👈 Галочка автоматического выбора направлений
                'options'             # Ручной ввод вариантов
            )
        }),
    )
    ordering = ('order',)
    verbose_name = "Вопрос"
    verbose_name_plural = "📝 Конструктор анкеты"

class RecruitmentAttachmentInline(admin.TabularInline):
    model = RecruitmentAttachment
    extra = 0
    fields = ('label', 'file', 'preview')
    readonly_fields = ('preview',)
    verbose_name = "Файл"
    verbose_name_plural = "📎 Вложения"

    def preview(self, obj):
        if not obj.file: return "—"
        if obj.file.url.lower().endswith(('.png', '.jpg', '.jpeg', '.gif', '.webp')):
            return format_html('<a href="{}" target="_blank"><img src="{}" style="height:50px;"></a>', obj.file.url, obj.file.url)
        return format_html('<a href="{}" target="_blank">📄 Скачать</a>', obj.file.url)
    preview.short_description = "Превью"


@admin.register(Recruitment)
class RecruitmentAdmin(admin.ModelAdmin):
    list_display = ('title', 'dates_display', 'api_link_btn')
    inlines = [RecruitmentQuestionInline] 
    save_on_top = True

    fieldsets = (
        ('📌 Основная информация', {
            'fields': ('title', 'slug', 'description') 
        }),
        ('📅 Сроки проведения', {
            'fields': (('start_date', 'end_date'),),
            'description': 'Если дедлайн прошел, сервер автоматически перестанет принимать заявки.'
        }),
    )

    def dates_display(self, obj):
        s = obj.start_date.strftime('%d.%m.%y %H:%M') if obj.start_date else "Открыто"
        e = obj.end_date.strftime('%d.%m.%y %H:%M') if obj.end_date else "Бессрочно"
        return f"{s} — {e}"
    dates_display.short_description = "Период приема"

    def api_link_btn(self, obj):
        if not obj.slug: return "-"
        try:
            url = reverse('recruitment-detail', kwargs={'slug': obj.slug}) 
            return format_html('<a href="{}" target="_blank" style="background:#3b82f6; color:white; padding:3px 8px; border-radius:4px; text-decoration:none;">JSON</a>', url)
        except: return "-"
    api_link_btn.short_description = "API"


@admin.register(RecruitmentApplication)
class RecruitmentApplicationAdmin(admin.ModelAdmin):
    list_display = ('id', 'recruitment', 'volunteer_display', 'status_badge', 'is_archived_badge', 'created_at')
    list_filter = ('is_archived', 'status', 'recruitment', 'created_at')
    readonly_fields = ('created_at', 'answers_table')
    
    # 👈 1. Включаем саму строку поиска в админке
    search_fields = ('volunteer__name', 'volunteer__login')

    actions = ['mark_accepted', 'mark_rejected', 'mark_archived', 'unmark_archived']

    # 👈 2. Умный поиск (ищет и в профиле, и внутри JSON-ответов)
    def get_search_results(self, request, queryset, search_term):
        if search_term:
            # Cast превращает JSON в обычный текст, что защищает от ошибок базы данных,
            # и позволяет найти ФИО, на какой бы вопрос (q_1, q_2 и т.д.) кандидат ни ответил.
            queryset = queryset.annotate(
                answers_text=Cast('answers', TextField())
            ).filter(
                Q(volunteer__name__icontains=search_term) | 
                Q(volunteer__login__icontains=search_term) |
                Q(answers_text__icontains=search_term)
            )
            return queryset, False
            
        return super().get_search_results(request, queryset, search_term)

    fieldsets = (
        ('Инфо о заявке', {
            'fields': ('recruitment', 'status', 'is_archived', 'created_at')
        }),
        ('📋 Ответы анкеты', {
            'fields': ('answers_table',)
        }),
    )

    def is_archived_badge(self, obj):
        if obj.is_archived:
            return format_html('<span style="color: gray;">📦 В архиве</span>')
        return format_html('<span style="color: green;">Активна</span>')
    is_archived_badge.short_description = "Архив"

    def volunteer_display(self, obj):
        # 1. Пытаемся достать ФИО из JSON ответов (в первую очередь)
        if obj.answers and isinstance(obj.answers, dict):
            # Сначала пытаемся найти вопрос по ключевым словам
            for k, v in obj.answers.items():
                if any(word in k.lower() for word in ['имя', 'фио', 'name', 'фамилия']):
                    if isinstance(v, str) and v.strip():
                        return v
            
            # Если по словам не нашли, просто берем самый первый ответ (как вы и просили)
            vals = list(obj.answers.values())
            if vals and isinstance(vals[0], str):
                return vals[0]
                
        # 2. Фолбек: если анкета пустая, но есть привязанный аккаунт
        if hasattr(obj, 'volunteer') and obj.volunteer:
            return f"{obj.volunteer.name} (@{obj.volunteer.login})"
            
        return "Гость"
    volunteer_display.short_description = "Кандидат"

    def status_badge(self, obj):
        colors = {'pending': '#f59e0b', 'accepted': '#10b981', 'rejected': '#ef4444'}
        labels = {'pending': '⏳ Ожидает', 'accepted': '✅ Принят', 'rejected': '❌ Отказ'}
        return format_html(
            '<span style="background:{}; color:white; padding:4px 8px; border-radius:12px; font-weight:bold;">{}</span>',
            colors.get(obj.status, '#666'),
            labels.get(obj.status, obj.status)
        )
    status_badge.short_description = "Статус"

    def answers_table(self, obj):

        attachments_list = list(obj.files.all())
        
        # Собираем все URL из таблицы вложений в список
        all_attachment_urls = [att.file.url for att in attachments_list if att.file]

        # =========================================================
        # 🔍 ДИАГНОСТИЧЕСКАЯ ПАНЕЛЬ (Покажет правду прямо в админке)
        # =========================================================
        rendered_urls = set()
        if not obj.answers and not attachments_list:
            return mark_safe("Нет ответов")
        html = '<table style="width:100%; border-collapse: collapse;">'
        
        # 2. Выводим ответы из JSON анкеты
        if obj.answers:
            for k, v in obj.answers.items():
                label = k
                question = None

                if k.startswith('q_') and k[2:].isdigit():
                    question = RecruitmentQuestion.objects.filter(id=k[2:]).first()
                    if question: 
                        label = question.label
                
                if isinstance(v, list):
                    v = ", ".join(map(str, v))
                
                val_str = str(v).strip()
                matched_url = None

                # --- АГРЕССИВНЫЙ ПОИСК КАРТИНКИ ---
                # 1) Если само значение содержит ссылку или путь к файлу
                is_file_path = (
                    any(ext in val_str.lower() for ext in ['.jpg', '.jpeg', '.png', '.webp', '.gif', '.svg']) or
                    '/media/' in val_str or
                    '/recruitments/' in val_str or
                    val_str.startswith('http://') or
                    val_str.startswith('https://')
                )
                if is_file_path:
                    matched_url = val_str
                
                # 2) Если это вопрос с типом "photo" (или в названии есть слово фото/photo), берём первый свободный URL из базы
                elif (question and getattr(question, 'field_type', '') == 'photo') or ('фото' in label.lower()) or ('photo' in label.lower()):
                    for url in all_attachment_urls:
                        if url not in rendered_urls:
                            matched_url = url
                            break
                # ----------------------------------

                if matched_url:
                    rendered_urls.add(matched_url)
                    v_formatted = f'''
                        <div style="margin: 10px 0;">
                            <a href="{matched_url}" target="_blank" title="Нажмите, чтобы открыть оригинал">
                                <img src="{matched_url}" style="max-height: 800px; max-width: 950px; width: 100%; border-radius: 10px; object-fit: contain; border: 2px solid rgba(128,128,128,0.3); background: rgba(0,0,0,0.05); padding: 6px; box-shadow: 0 4px 14px rgba(0,0,0,0.18);" />
                            </a>
                        </div>
                    '''
                else:
                    v_formatted = val_str
                
                # color: inherit и opacity: 0.9 решают проблему с черным текстом в темной теме Jazzmin
                html += f'''
                    <tr style="border-bottom: 1px solid rgba(128,128,128,0.2);">
                        <td style="padding: 14px 10px; width: 35%; opacity: 0.9; font-weight: 600; font-size: 14px; vertical-align: top; color: inherit;">{label}</td>
                        <td style="padding: 14px 10px; vertical-align: top; font-size: 14px; font-weight: 500; color: inherit;">{v_formatted}</td>
                    </tr>
                '''

        # 3. Если в базе вложений остались фото, которые не привязались к вопросам — выводим их в конце таблицы
        for url in all_attachment_urls:
            if url in rendered_urls:
                continue
                
            is_img = any(ext in url.lower() for ext in ['.jpg', '.jpeg', '.png', '.webp', '.gif'])
            if is_img:
                v_formatted = f'''
                <div style="margin: 10px 0; max-width: 520px; overflow: hidden;">
                    <a href="{url}" target="_blank" title="Нажмите, чтобы открыть оригинал">
                        <img src="{url}" style="
                            display: block;
                            max-height: 500px;
                            max-width: 500px;
                            width: auto;
                            height: auto;
                            border-radius: 10px;
                            object-fit: contain;
                            border: 2px solid rgba(128,128,128,0.3);
                            background: rgba(0,0,0,0.05);
                            padding: 6px;
                            box-shadow: 0 4px 14px rgba(0,0,0,0.18);
                        ">
                    </a>
                </div>
                '''
            else:
                v_formatted = f'<a href="{url}" target="_blank" style="color: #3b82f6; text-decoration: underline; font-weight: bold; font-size: 14px;">Скачать / Открыть файл</a>'
                
            html += f'''
                <tr style="border-bottom: 1px solid rgba(128,128,128,0.2);">
                    <td style="
                        padding: 14px 10px;
                        vertical-align: top;
                        color: inherit;
                        max-width: 550px;
                        overflow: hidden;
                    ">
                    <td style="padding: 14px 10px; vertical-align: top; color: inherit;">{v_formatted}</td>
                </tr>
            '''

        html += '</table>'
        return mark_safe(html)
        
    answers_table.short_description = "Ответы пользователя"

    @admin.action(description="✅ Принять выбранные заявки")
    def mark_accepted(self, request, queryset):
        queryset.update(status='accepted')

    @admin.action(description="❌ Отклонить выбранные заявки")
    def mark_rejected(self, request, queryset):
        queryset.update(status='rejected')

    @admin.action(description="📦 Переместить в АРХИВ (скрыть)")
    def mark_archived(self, request, queryset):
        queryset.update(is_archived=True)

    @admin.action(description="♻️ Достать из АРХИВА")
    def unmark_archived(self, request, queryset):
        queryset.update(is_archived=False)

class ChatMessageInline(admin.TabularInline):
    model = ChatMessage
    extra = 0
    readonly_fields = ('sender', 'text', 'created_at')
    can_delete = False

@admin.register(ChatSession)
class ChatSessionAdmin(admin.ModelAdmin):
    list_display = ('session_id', 'created_at')
    inlines = [ChatMessageInline]


# Inline-класс для отображения участников прямо внутри страницы мини-команды
class MiniTeamMembershipInline(admin.TabularInline):
    model = MiniTeamMembership
    extra = 1  # Количество пустых строк для добавления новых участников
    raw_id_fields = ('volunteer', 'assigned_by') # Чтобы не грузить весь список волонтеров в dropdown


@admin.register(MiniTeam)
class MiniTeamAdmin(admin.ModelAdmin):
    list_display = ('title', 'get_parent_group', 'created_at')
    list_filter = ('direction', 'command')
    search_fields = ('title',)
    inlines = [MiniTeamMembershipInline] # Подключаем таблицу участников

    def get_parent_group(self, obj):
        """Показывает, к чему привязана мини-команда"""
        if obj.direction:
            return f"Направление: {obj.direction.name}"
        if obj.command:
            return f"Команда: {obj.command.title}"
        return "—"
    get_parent_group.short_description = "Привязка"


class ExtraRoleInline(admin.TabularInline):
    model = ExtraRole
    extra = 1


@admin.register(MiniTeamMembership)
class MiniTeamMembershipAdmin(admin.ModelAdmin):
    list_display = ('miniteam', 'volunteer', 'role', 'assigned_by')
    list_filter = ('role', 'miniteam')
    search_fields = ('volunteer__name', 'volunteer__login', 'miniteam__title')
    raw_id_fields = ('volunteer', 'miniteam', 'assigned_by')
    inlines = [ExtraRoleInline]


@admin.register(SponsorTask)
class SponsorTaskAdmin(admin.ModelAdmin):
    list_display = ('sponsor_name', 'miniteam', 'assigned_volunteer', 'status', 'created_at')
    list_filter = ('status', 'miniteam')
    search_fields = ('sponsor_name', 'assigned_volunteer__name', 'assigned_volunteer__login')
    raw_id_fields = ('miniteam', 'assigned_volunteer')
    
    # Раскрашиваем статусы для красоты в админке
    def get_status_html(self, obj):
        colors = {
            'pending': 'orange',
            'review': 'blue',
            'agreed': 'green',
            'rejected': 'red'
        }
        color = colors.get(obj.status, 'black')
        return format_html('<span style="color: {}; font-weight: bold;">{}</span>', color, obj.get_status_display())
    get_status_html.short_description = 'Вердикт'