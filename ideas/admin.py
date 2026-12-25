from django.contrib import admin

from .models import Idea


@admin.register(Idea)
class IdeaAdmin(admin.ModelAdmin):
    """Просмотр и удаление. Отвечать нужно в панели президента: оттуда автору уходит уведомление."""

    list_display = ("title", "shown_author", "status", "is_private", "created_at")
    list_filter = ("status", "is_private")
    search_fields = ("title", "text")
    fields = ("title", "text", "shown_author", "is_private", "status", "reply", "created_at")
    readonly_fields = fields

    @admin.display(description="Автор")
    def shown_author(self, idea):
        return idea.public_author or "Анонимно"

    def has_add_permission(self, request):
        return False
