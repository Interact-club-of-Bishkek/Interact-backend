from django.apps import AppConfig


class PhotosConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "photos"
    verbose_name = "Фото клуба"

    def ready(self):
        from django.db.models.signals import post_delete

        from .models import delete_files

        # Сигнал, а не метод delete(): файлы стираются и тогда, когда удаляют сразу несколько в админке
        post_delete.connect(delete_files, sender="photos.ClubPhoto", dispatch_uid="club_photo_files")
