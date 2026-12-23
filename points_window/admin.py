from django.contrib import admin

from .models import PointsWindow


@admin.register(PointsWindow)
class PointsWindowAdmin(admin.ModelAdmin):
    list_display = ("__str__", "submission_deadline", "is_review_open", "review_deadline")
    list_editable = ("submission_deadline", "is_review_open", "review_deadline")
    list_display_links = ("__str__",)

    def has_add_permission(self, request):
        return not PointsWindow.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False

    def save_model(self, request, obj, form, change):
        # Включили проверку, а дедлайн уже прошёл — убираем старый дедлайн, иначе она сразу закроется
        from django.utils import timezone
        if obj.is_review_open and obj.review_deadline and obj.review_deadline <= timezone.now() \
                and "is_review_open" in form.changed_data:
            obj.review_deadline = None
        super().save_model(request, obj, form, change)
