from django.apps import AppConfig


class FeedbackConfig(AppConfig):
    """В журнал изменений (logs/audit.py) приложение не входит: там был бы виден автор анонимного обращения."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "feedback"
    verbose_name = "Книга жалоб и идей"
