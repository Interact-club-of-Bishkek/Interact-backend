from django.contrib import admin

from .models import Challenge


@admin.register(Challenge)
class ChallengeAdmin(admin.ModelAdmin):
    """Просмотр и правка. Объявлять нужно в панели президента: оттуда уходят уведомления."""

    list_display = ("title", "task", "goal", "starts_on", "ends_on", "completed_at")
    readonly_fields = ("completed_at",)

    def has_add_permission(self, request):
        return False
