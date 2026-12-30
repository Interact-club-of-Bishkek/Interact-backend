from django.apps import AppConfig


class PhotosConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "photos"
    verbose_name = "Фотоархив проектов"

    def ready(self):
        from django.db.models.signals import post_delete

        from .models import delete_files

        # Сигнал, а не метод delete(): файлы стираются и тогда, когда фото уходит вместе с проектом
        post_delete.connect(delete_files, sender="photos.ProjectPhoto", dispatch_uid="project_photo_files")
