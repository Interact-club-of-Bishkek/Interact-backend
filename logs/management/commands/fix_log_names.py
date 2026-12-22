"""Обновляет подписи объектов в журнале, записанные как «ActivitySubmission object (123)»."""
import re

from django.apps import apps
from django.core.management.base import BaseCommand

from logs.models import ActionLog

GENERIC = re.compile(r" object \(\d+\)$")


class Command(BaseCommand):
    help = "Заменяет безликие подписи объектов в журнале изменений на понятные (кто и что)"

    def handle(self, *args, **options):
        fixed = 0
        for log in ActionLog.objects.exclude(model_label="").iterator():
            if not GENERIC.search(log.object_repr or "") or not log.object_id:
                continue
            try:
                model = apps.get_model(log.model_label)
            except LookupError:
                continue
            obj = model._base_manager.filter(pk=log.object_id).first()
            if obj is None:
                continue
            name = str(obj)[:255]
            if not GENERIC.search(name):
                ActionLog.objects.filter(pk=log.pk).update(object_repr=name)
                fixed += 1
        self.stdout.write(self.style.SUCCESS(f"Готово. Обновлено подписей: {fixed}"))
