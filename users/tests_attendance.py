from datetime import datetime, timedelta

from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from directions.models import VolunteerDirection
from meetings.models import Meeting, MeetingResponse
from users.models import Attendance, Volunteer


class AttendanceJournalTests(TestCase):
    url = "/api/attendance/"

    def setUp(self):
        self.today = timezone.localdate()
        self.curator = self.person("cur", role="curator")
        self.sport = VolunteerDirection.objects.create(name="Спорт", responsible=self.curator)
        self.media = VolunteerDirection.objects.create(name="Медиа")
        self.anna = self.person("anna", self.sport)
        self.bek = self.person("bek", self.media)

    def person(self, login, *directions, role="volunteer"):
        person = Volunteer.objects.create_user(login=login, password="x12345678", name=login.title(), role=role)
        person.direction.set(directions)
        return person

    def api(self, person):
        client = APIClient()
        client.force_authenticate(person)
        return client

    def meeting(self, day=None, **extra):
        # 23:30 по Бишкеку: по UTC это ещё предыдущая половина дня, дата должна остаться местной
        start = timezone.make_aware(datetime.combine(day or self.today, datetime.min.time())) + timedelta(hours=23, minutes=30)
        return Meeting.objects.create(title="Сбор", place="Офис", starts_at=start, respond_until=start, **extra)

    def journal(self, person=None, direction=None, month=None):
        return self.api(person or self.curator).get(f"{self.url}month_journal/", {
            "direction_id": (direction or self.sport).pk, "month": month or f"{self.today:%Y-%m}"})

    def mark(self, person=None, direction=None, volunteer=None, **extra):
        record = {"volunteer_id": (volunteer or self.anna).pk, "date": self.today, "status": "present", **extra}
        return self.api(person or self.curator).post(f"{self.url}mark_bulk/", {
            "direction_id": (direction or self.sport).pk, "records": [record]}, format="json")

    def test_dates_come_from_meetings(self):
        club = self.meeting()
        self.meeting(direction=self.sport)
        MeetingResponse.objects.create(meeting=club, volunteer=self.anna, will_attend=False, reason="Экзамен")
        data = self.journal().json()
        self.assertEqual(data["dates"], [self.today.isoformat()])
        self.assertEqual(data["meetings"], {self.today.isoformat(): ["Сбор", "Сбор"]})
        self.assertEqual([v["name"] for v in data["volunteers"]], ["Anna"])
        self.assertEqual(data["volunteers"][0]["answers"][self.today.isoformat()]["reason"], "Экзамен")

    def test_other_cancelled_and_future_meetings_are_not_shown(self):
        self.meeting(direction=self.media)
        self.meeting(is_cancelled=True)
        tomorrow = self.today + timedelta(days=1)
        self.meeting(tomorrow)
        self.assertEqual(self.journal(month=f"{tomorrow:%Y-%m}").json()["dates"], [])

    def test_curator_marks_own_volunteers(self):
        for status in ("present", "absent", "excused"):
            self.assertEqual(self.mark(status=status).status_code, 200)
            record = Attendance.objects.get()
            self.assertEqual((record.volunteer, record.direction, record.status, record.marked_by),
                             (self.anna, self.sport, status, self.curator))
        self.assertEqual(self.journal().json()["volunteers"][0]["records"], {self.today.isoformat(): "excused"})
        self.assertEqual(self.mark(status=None).status_code, 200)
        self.assertFalse(Attendance.objects.exists())

    def test_foreign_journals_are_closed(self):
        self.assertEqual(self.journal(direction=self.media).status_code, 403)
        self.assertEqual(self.mark(direction=self.media, volunteer=self.bek).status_code, 403)
        self.assertEqual(self.mark(volunteer=self.bek).status_code, 400)
        self.assertEqual(self.journal(self.anna).status_code, 403)
        self.assertEqual(self.mark(self.anna).status_code, 403)
        self.assertEqual(self.api(None).get(f"{self.url}directions/").status_code, 401)
        self.assertFalse(Attendance.objects.exists())

    def test_bailiff_and_president_keep_all_directions(self):
        for role in ("bailiff_activity", "president"):
            person = self.person(role, role=role)
            self.assertEqual(len(self.api(person).get(f"{self.url}directions/").json()), 2)
            self.assertEqual(self.mark(person, self.media, self.bek).status_code, 200)
        self.assertEqual([d["name"] for d in self.api(self.curator).get(f"{self.url}directions/").json()], ["Спорт"])

    def test_bailiff_does_not_see_reasons(self):
        MeetingResponse.objects.create(meeting=self.meeting(), volunteer=self.anna, will_attend=False, reason="Экзамен")
        data = self.journal(self.person("b", role="bailiff_activity")).json()
        self.assertEqual(data["volunteers"][0]["answers"], {})

    def test_bad_data(self):
        self.assertEqual(self.mark(date=self.today + timedelta(days=1)).status_code, 400)
        self.assertEqual(self.mark(status="x").status_code, 400)
        self.assertEqual(self.mark(date="x").status_code, 400)
        self.assertEqual(self.journal(month="2026-13").status_code, 400)
        self.assertEqual(self.api(self.curator).get(f"{self.url}month_journal/", {"direction_id": "x", "month": "2026-12"}).status_code, 403)
