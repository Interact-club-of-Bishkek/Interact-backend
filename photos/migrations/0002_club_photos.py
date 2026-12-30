from django.db import migrations


class Migration(migrations.Migration):
    """Фото больше не привязаны к проектам: одна общая галерея клуба."""

    dependencies = [("photos", "0001_initial")]

    operations = [
        migrations.RenameModel("ProjectPhoto", "ClubPhoto"),
        migrations.RemoveField("clubphoto", "project"),
        migrations.AlterModelOptions("clubphoto", {
            "ordering": ["-created_at", "-pk"], "verbose_name": "Фото клуба", "verbose_name_plural": "Фото клуба"}),
    ]
