from django.contrib import admin

from .models import PasswordResetCode


@admin.register(PasswordResetCode)
class PasswordResetCodeAdmin(admin.ModelAdmin):
    list_display = ("volunteer", "email", "created_at", "expires_at", "attempts", "used_at")
    list_filter = ("created_at",)
    search_fields = ("volunteer__name", "volunteer__login", "email")
    readonly_fields = ("volunteer", "email", "created_at", "expires_at", "attempts", "used_at")
    exclude = ("code_hash",)

    def has_add_permission(self, request):
        return False
