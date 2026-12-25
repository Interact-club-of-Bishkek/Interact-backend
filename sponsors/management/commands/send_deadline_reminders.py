"""Напоминания по спонсорам за час до времени дедлайна. С --loop работает постоянно (см. entrypoint.sh)."""
import logging
import time

from django.core.management.base import BaseCommand
from django.db import close_old_connections

from sponsors.reminders import send_due_reminders

logger = logging.getLogger(__name__)
EVERY = 60  # секунд между проверками


class Command(BaseCommand):
    help = "Напоминает волонтёрам об отметках по спонсорам за час до дедлайна"
    requires_system_checks = []

    def add_arguments(self, parser):
        parser.add_argument("--loop", action="store_true", help="проверять каждую минуту, пока не остановят")

    def handle(self, *args, loop=False, **options):
        if not loop:
            self.stdout.write(f"Отправлено напоминаний: {send_due_reminders()}")
            return
        while True:
            close_old_connections()
            try:
                send_due_reminders()
            except Exception:  # база перезапускается или сбой в одной проверке: попробуем через минуту
                logger.exception("Напоминания о дедлайне не отправлены")
            time.sleep(EVERY)
