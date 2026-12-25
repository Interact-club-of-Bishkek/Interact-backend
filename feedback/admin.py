from django.contrib import admin

from .models import Appeal


@admin.register(Appeal)
class AppealAdmin(admin.ModelAdmin):
    """Просмотр и удаление. Отвечать нужно в панели президента: оттуда автору уходит уведомление."""

    list_display = ("title", "kind", "shown_author", "is_public", "status", "created_at")
    list_filter = ("kind", "is_public", "status")
    search_fields = ("title", "text")
    fields = ("kind", "title", "text", "shown_author", "is_public", "status", "reply", "created_at")
    readonly_fields = fields

    @admin.display(description="Автор")
    def shown_author(self, appeal):
        return appeal.public_author or "Анонимно"

    def has_add_permission(self, request):
        return False
