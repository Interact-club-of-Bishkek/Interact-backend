from django.contrib import admin

from .models import MiniTeamPlan, SponsorCheckin


@admin.register(MiniTeamPlan)
class MiniTeamPlanAdmin(admin.ModelAdmin):
    list_display = ("miniteam", "project", "deadline", "deadline_time")
    list_filter = ("deadline",)
    search_fields = ("miniteam__title", "project__name")
    raw_id_fields = ("miniteam", "project")


@admin.register(SponsorCheckin)
class SponsorCheckinAdmin(admin.ModelAdmin):
    list_display = ("sponsor", "date", "status", "volunteer", "comment")
    list_filter = ("status", "date")
    search_fields = ("sponsor__sponsor_name", "volunteer__name")
    raw_id_fields = ("sponsor", "volunteer")
