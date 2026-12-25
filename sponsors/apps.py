from django.apps import AppConfig


class SponsorsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "sponsors"
    verbose_name = "База спонсоров"

    def ready(self):
        from django.db.models.signals import post_save

        from .services import track_sponsor

        post_save.connect(track_sponsor, sender="users.SponsorTask", dispatch_uid="sponsor_tracking")
