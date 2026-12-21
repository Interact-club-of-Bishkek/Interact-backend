import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="PasswordResetCode",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("code_hash", models.CharField(max_length=128)),
                ("email", models.EmailField(max_length=254, verbose_name="Куда отправлен")),
                ("created_at", models.DateTimeField(auto_now_add=True, verbose_name="Создан")),
                ("expires_at", models.DateTimeField(verbose_name="Действует до")),
                ("attempts", models.PositiveSmallIntegerField(default=0, verbose_name="Неверных попыток")),
                ("used_at", models.DateTimeField(blank=True, null=True, verbose_name="Использован")),
                ("volunteer", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,
                                                related_name="password_reset_codes",
                                                to=settings.AUTH_USER_MODEL, verbose_name="Волонтер")),
            ],
            options={
                "verbose_name": "Код сброса пароля",
                "verbose_name_plural": "Коды сброса пароля",
                "ordering": ["-created_at"],
            },
        ),
    ]
