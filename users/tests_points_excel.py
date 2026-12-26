"""Итоговая таблица баллов (Excel) и рейтинг на сайте."""
from decimal import Decimal
from io import BytesIO

from django.test import TestCase
from openpyxl import load_workbook
from rest_framework.test import APIClient

from commands.models import Command
from directions.models import VolunteerDirection
from users.models import ActivitySubmission, ActivityTask, Volunteer


class PointsTableTests(TestCase):
    def setUp(self):
        self.eco = VolunteerDirection.objects.create(name="ЭКО")
        self.media = VolunteerDirection.objects.create(name="Медиа: фото/видео")
        self.task = ActivityTask.objects.create(title="Уборка парка", points=Decimal("2.5"))
        self.anna = self.volunteer("Анна", self.eco, self.media)
        self.bek = self.volunteer("Бек", self.eco)
        self.gone = self.volunteer("Ушедший", self.eco, is_active=False)
        self.approve(self.anna, quantity=2)
        self.approve(self.bek, points_awarded=Decimal("7"))
        self.approve(self.gone, points_awarded=Decimal("100"))
        ActivitySubmission.objects.create(volunteer=self.anna, task=self.task, quantity=9)  # не проверено
        self.client = APIClient()
        self.client.force_authenticate(
            Volunteer.objects.create_user(login="bailiff", password="x12345678", role="bailiff_activity"))

    def volunteer(self, name, *directions, **extra):
        person = Volunteer.objects.create_user(login=name, password="x12345678", name=name, **extra)
        person.direction.set(directions)
        return person

    def approve(self, person, **extra):
        return ActivitySubmission.objects.create(
            volunteer=person, status="approved", **{"task": self.task, **extra})

    def book(self):
        response = self.client.get("/api/attendance/download_all_stats_excel/")
        self.assertEqual(response.status_code, 200)
        return load_workbook(BytesIO(b"".join(response.streaming_content)))

    @staticmethod
    def rows(sheet, first, last):
        return [list(row) for row in sheet.iter_rows(min_row=5, min_col=first, max_col=last, values_only=True)]

    def test_inactive_volunteers_are_nowhere_in_the_workbook(self):
        values = [str(cell) for sheet in self.book() for row in sheet.iter_rows(values_only=True) for cell in row]
        self.assertFalse([value for value in values if "Ушедший" in value])

    def test_ranking_and_average_count_only_active(self):
        rows = self.rows(self.book()["ЭКО"], 2, 5)
        self.assertEqual(rows[:3], [[1, "Бек", 1, 7], [2, "Анна", 1, 5], [None, "Среднее по направлению", None, 6]])

    def test_summary_lists_each_person_once(self):
        rows = self.rows(self.book()["Итоги"], 2, 6)
        self.assertEqual([row[1] for row in rows if row[1]], ["Бек", "Анна"])
        self.assertEqual(rows[1][2], "Медиа: фото/видео, ЭКО")

    def test_equal_points_share_a_place(self):
        self.approve(self.anna, points_awarded=Decimal("2"))
        self.volunteer("Вика", self.eco)
        rows = self.rows(self.book()["ЭКО"], 2, 3)
        self.assertEqual(rows[:3], [[1, "Анна"], [1, "Бек"], [3, "Вика"]])

    def test_tasks_are_grouped_by_command_with_general_last(self):
        command = Command.objects.create(title="Фандрайзинг")
        self.approve(self.anna, task=ActivityTask.objects.create(title="=1+1", points=1, command=command))
        rows = self.rows(self.book()["ЭКО"], 10, 11)  # Анна вторая в рейтинге
        self.assertEqual([row[0] for row in rows[:4]], ["Фандрайзинг", "=1+1", "Общие задания", "Уборка парка ×2"])
        self.assertEqual(self.book()["ЭКО"]["J6"].data_type, "s")

    def test_direction_with_only_inactive_has_no_sheet_and_empty_book_opens(self):
        Volunteer.objects.filter(role="volunteer").update(is_active=False)
        self.assertEqual(self.book().sheetnames, ["Итоги"])

    def test_site_rating_skips_inactive(self):
        data = self.client.get("/api/attendance/stats_by_month/").data
        eco = next(item for item in data if item["direction_id"] == self.eco.id)
        self.assertEqual({person["name"] for person in eco["volunteers"]}, {"Анна", "Бек"})
