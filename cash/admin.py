from django.contrib import admin

from .models import CashEntry


@admin.register(CashEntry)
class CashEntryAdmin(admin.ModelAdmin):
    """Только просмотр. Записи и фото чеков ведут кураторы и президент в своих панелях."""

    list_display = ("date", "project", "kind", "amount", "title", "has_receipt", "created_by")
    list_filter = ("kind", "project")
    search_fields = ("title", "project__name")
    exclude = ("receipt",)

    @admin.display(description="Чек", boolean=True)
    def has_receipt(self, entry):
        return bool(entry.receipt)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
