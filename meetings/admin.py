from django.contrib import admin

from .models import Meeting, MeetingResponse


class MeetingResponseInline(admin.TabularInline):
    model = MeetingResponse
    extra = 0
    autocomplete_fields = ("volunteer",)


@admin.register(Meeting)
class MeetingAdmin(admin.ModelAdmin):
    """Просмотр и правка. Объявлять собрания нужно в панели президента: оттуда уходят уведомления."""

    list_display = ("title", "starts_at", "respond_until", "direction", "is_cancelled", "created_by")
    list_filter = ("is_cancelled", "direction", "starts_at")
    search_fields = ("title", "place")
    inlines = [MeetingResponseInline]

    def has_add_permission(self, request):
        return False
