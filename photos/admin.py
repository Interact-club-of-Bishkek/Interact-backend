from django.contrib import admin
from django.utils.html import format_html

from .models import ProjectPhoto


@admin.register(ProjectPhoto)
class ProjectPhotoAdmin(admin.ModelAdmin):
    """Просмотр и удаление. Одобряет фото президент в своей панели."""

    list_display = ("preview", "project", "author", "created_at", "approved_at")
    list_filter = (("approved_at", admin.EmptyFieldListFilter), "project")
    list_select_related = ("project", "author")
    fields = ("preview", "project", "author", "created_at", "approved_at")

    @admin.display(description="Фото")
    def preview(self, photo):
        return format_html('<a href="{}" target="_blank"><img src="{}" height="80" alt=""></a>',
                           photo.image.url, photo.thumb.url)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
