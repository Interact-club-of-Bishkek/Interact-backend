from django.apps import AppConfig


class LeavingConfig(AppConfig):
    """В журнал изменений (logs/audit.py) приложение не входит: причину ухода видят только президент и администраторы."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "leaving"
    verbose_name = "Анкеты ухода"
