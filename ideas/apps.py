from django.apps import AppConfig


class IdeasConfig(AppConfig):
    """В журнал изменений (logs/audit.py) приложение не входит: там был бы виден автор анонимной идеи."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "ideas"
    verbose_name = "Ящик идей"
