from datetime import timedelta
from decimal import Decimal

from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from directions.models import VolunteerDirection
from users.models import ActivitySubmission, ActivityTask, AppSettings, Volunteer

from .models import PointsWindow


def make_user(login, role="volunteer", **extra):
    return Volunteer.objects.create_user(login=login, password="pass12345", role=role, **extra)


class SubmissionDeadlineTests(TestCase):
    def setUp(self):
        AppSettings.objects.create(is_points_submission_open=True)
        self.task = ActivityTask.objects.create(title="Уборка", points=Decimal("5"))
        self.vol = make_user("vol")
        self.client = APIClient()
        self.client.force_authenticate(self.vol)

    def test_future_deadline_keeps_open_and_is_shown(self):
        PointsWindow.objects.create(submission_deadline=timezone.now() + timedelta(days=1))
        resp = self.client.post("/api/activities/", {"task": self.task.id}, format="json")
        self.assertEqual(resp.status_code, 201, resp.data)
        disc = self.client.get("/api/discovery/").data
        self.assertTrue(disc["is_points_submission_open"])
        self.assertTrue(disc["points_submission_deadline"])

    def test_past_deadline_closes_submission(self):
        PointsWindow.objects.create(submission_deadline=timezone.now() - timedelta(minutes=1))
        resp = self.client.post("/api/activities/", {"task": self.task.id}, format="json")
        self.assertEqual(resp.status_code, 403)
        self.assertFalse(AppSettings.objects.get().is_points_submission_open)
        self.assertFalse(APIClient().get("/api/settings/").data["is_points_submission_open"])


class ReviewWindowTests(TestCase):
    def setUp(self):
        AppSettings.objects.create(is_points_submission_open=True)
        self.direction = VolunteerDirection.objects.create(name="Экология")
        self.curator = make_user("cur", role="curator")
        self.direction.responsible = self.curator
        self.direction.save()
        self.vol = make_user("vol")
        self.task = ActivityTask.objects.create(title="Уборка", points=Decimal("5"))
        self.sub = ActivitySubmission.objects.create(volunteer=self.vol, task=self.task, direction=self.direction)
        self.president = make_user("pres", role="president")
        self.client = APIClient()

    def close_review(self, **kw):
        PointsWindow.objects.update_or_create(pk=1, defaults=kw)

    def test_curator_can_review_when_open(self):
        self.client.force_authenticate(self.curator)
        resp = self.client.patch(f"/api/curator/submissions/{self.sub.id}/", {"status": "approved"}, format="json")
        self.assertEqual(resp.status_code, 200, resp.data)

    def test_curator_blocked_when_closed(self):
        self.close_review(is_review_open=False)
        self.client.force_authenticate(self.curator)
        resp = self.client.patch(f"/api/curator/submissions/{self.sub.id}/", {"status": "approved"}, format="json")
        self.assertEqual(resp.status_code, 403)
        self.assertIn("закрыт", resp.data["error"])
        resp = self.client.post("/api/curator/submissions/approve_all/", format="json")
        self.assertEqual(resp.status_code, 403)
        resp = self.client.patch(f"/api/activities/{self.sub.id}/", {"status": "approved"}, format="json")
        self.assertEqual(resp.status_code, 403)
        self.sub.refresh_from_db()
        self.assertEqual(self.sub.status, "pending")

    def test_past_review_deadline_closes(self):
        self.close_review(review_deadline=timezone.now() - timedelta(seconds=5))
        self.client.force_authenticate(self.curator)
        resp = self.client.post("/api/curator/submissions/approve_all/", format="json")
        self.assertEqual(resp.status_code, 403)
        self.assertFalse(PointsWindow.objects.get().is_review_open)

    def test_president_can_review_when_closed(self):
        self.close_review(is_review_open=False)
        self.client.force_authenticate(self.president)
        resp = self.client.patch(f"/api/activities/{self.sub.id}/", {"status": "approved"}, format="json")
        self.assertEqual(resp.status_code, 200, resp.data)


class PresidentDeadlineApiTests(TestCase):
    def setUp(self):
        AppSettings.objects.create(is_points_submission_open=True)
        self.client = APIClient()
        self.client.force_authenticate(make_user("pres", role="president"))

    def test_set_and_clear_deadlines(self):
        resp = self.client.patch("/api/president/settings/", {
            "points_submission_deadline": "2099-12-31T18:00",
            "points_review_deadline": "2099-12-31T20:30",
            "is_points_review_open": True,
        }, format="json")
        self.assertEqual(resp.status_code, 200, resp.data)
        p = resp.data["points"]
        self.assertTrue(p["points_submission_deadline"].startswith("2099-12-31T18:00"))
        self.assertTrue(p["points_review_deadline"].startswith("2099-12-31T20:30"))
        # время трактуется как бишкекское (+06:00)
        self.assertEqual(PointsWindow.objects.get().submission_deadline.hour, 12)

        resp = self.client.patch("/api/president/settings/", {"points_submission_deadline": None}, format="json")
        self.assertIsNone(resp.data["points"]["points_submission_deadline"])

    def test_bad_date(self):
        resp = self.client.patch("/api/president/settings/", {"points_review_deadline": "завтра"}, format="json")
        self.assertEqual(resp.status_code, 400)

    def test_reopen_clears_past_deadline(self):
        PointsWindow.objects.create(submission_deadline=timezone.now() - timedelta(hours=1))
        self.assertFalse(self.client.get("/api/president/settings/").data["points"]["is_points_submission_open"])
        resp = self.client.patch("/api/president/settings/", {"is_points_submission_open": True}, format="json")
        self.assertTrue(resp.data["points"]["is_points_submission_open"])
        self.assertIsNone(resp.data["points"]["points_submission_deadline"])

    def test_curator_cannot_change(self):
        c = APIClient()
        c.force_authenticate(make_user("cur", role="curator"))
        resp = c.patch("/api/president/settings/", {"is_points_review_open": False}, format="json")
        self.assertEqual(resp.status_code, 403)
