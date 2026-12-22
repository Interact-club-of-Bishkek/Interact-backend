from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('logs', '0002_initial'),
    ]

    operations = [
        migrations.AddField(
            model_name='actionlog',
            name='user_repr',
            field=models.CharField(blank=True, default='', max_length=255, verbose_name='Кто (как был записан)'),
        ),
        migrations.AddField(
            model_name='actionlog',
            name='model_label',
            field=models.CharField(blank=True, db_index=True, default='', max_length=100, verbose_name='Модель (код)'),
        ),
        migrations.AddField(
            model_name='actionlog',
            name='object_repr',
            field=models.CharField(blank=True, default='', max_length=255, verbose_name='Объект'),
        ),
        migrations.AddField(
            model_name='actionlog',
            name='source',
            field=models.CharField(blank=True, choices=[('admin', 'Админка'), ('site', 'Сайт')], default='', max_length=20, verbose_name='Где'),
        ),
        migrations.AddField(
            model_name='actionlog',
            name='path',
            field=models.CharField(blank=True, default='', max_length=255, verbose_name='Адрес запроса'),
        ),
        migrations.AlterField(
            model_name='actionlog',
            name='action',
            field=models.CharField(choices=[('create', 'Создание'), ('update', 'Изменение'), ('delete', 'Удаление')], max_length=255, verbose_name='Действие'),
        ),
        migrations.AlterField(
            model_name='actionlog',
            name='timestamp',
            field=models.DateTimeField(auto_now_add=True, db_index=True, verbose_name='Время'),
        ),
    ]
