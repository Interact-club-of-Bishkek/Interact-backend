from django.urls import path

from .views import old_logs_redirect

# Сам журнал живёт по адресу /admin/logs/ (см. interact/urls.py), старый /logs/ ведёт туда
urlpatterns = [
    path("logs/", old_logs_redirect, name="old_system_logs"),
]
