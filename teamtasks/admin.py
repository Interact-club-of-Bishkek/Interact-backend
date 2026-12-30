from django.contrib import admin

from .models import TeamTask


@admin.register(TeamTask)
class TeamTaskAdmin(admin.ModelAdmin):
    list_display = ("title", "miniteam", "status", "deadline", "assignee")
    list_filter = ("status", "deadline")
    search_fields = ("title", "miniteam__title", "assignee__name")
    raw_id_fields = ("miniteam", "assignee")
