from django.core.management.base import BaseCommand

from users.models import Volunteer, recalc_volunteer_points


class Command(BaseCommand):
    help = "Пересчитать баллы всех волонтёров по принятым отчётам (Volunteer.point)."

    def handle(self, *args, **options):
        changed = 0
        for volunteer in Volunteer.objects.only('id', 'point'):
            before = volunteer.point
            recalc_volunteer_points(volunteer.id)
            volunteer.refresh_from_db(fields=['point'])
            if volunteer.point != before:
                changed += 1
                self.stdout.write(f"{volunteer.id}: {before} -> {volunteer.point}")
        self.stdout.write(self.style.SUCCESS(f"Готово. Исправлено баллов у волонтёров: {changed}"))
