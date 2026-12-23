from django.apps import AppConfig


class NotificationsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "notifications"
    verbose_name = "Уведомления в приложении"

    def ready(self):
        from django.db.models.signals import post_save

        from .services import on_project_saved

        post_save.connect(on_project_saved, sender="projects.Project", dispatch_uid="push_new_project")
