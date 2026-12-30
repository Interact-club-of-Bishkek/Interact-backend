from django.apps import AppConfig


class TeamTasksConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "teamtasks"
    verbose_name = "Доска задач мини-команд"

    def ready(self):
        from django.db.models.signals import post_delete

        from .services import release_tasks

        post_delete.connect(release_tasks, sender="users.MiniTeamMembership", dispatch_uid="release_team_tasks")
