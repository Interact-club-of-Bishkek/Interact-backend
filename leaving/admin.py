from django.contrib import admin

from interact.permissions import is_management

from .models import LeavingForm


@admin.register(LeavingForm)
class LeavingFormAdmin(admin.ModelAdmin):
    """Только просмотр и только для администрации. Решение принимают в панели президента: там же отключается вход."""

    list_display = ("volunteer", "reason", "status", "created_at")
    list_filter = ("status", "reason")
    search_fields = ("volunteer__name", "text")

    def has_module_permission(self, request):
        return is_management(request.user)

    def has_view_permission(self, request, obj=None):
        return is_management(request.user)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
