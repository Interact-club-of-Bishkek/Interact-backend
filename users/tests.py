from decimal import Decimal
from unittest import mock

from django.core.cache import cache
from django.test import TestCase
from rest_framework.test import APIClient

from commands.models import Command
from directions.models import VolunteerDirection
from users.models import ActivitySubmission, ActivityTask, AppSettings, Volunteer
from users.views import AIChatThrottle


def make_user(login, role="volunteer", **extra):
    return Volunteer.objects.create_user(login=login, password="pass12345", role=role, **extra)


class AuthTests(TestCase):
    def test_register_and_login(self):
        client = APIClient()
        resp = client.post("/api/register/", {"login": "newbie", "password": "pass12345"}, format="json")
        self.assertEqual(resp.status_code, 201)
        self.assertIn("access", resp.data)

        resp = client.post("/api/login/", {"login": "newbie", "password": "pass12345"}, format="json")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["role"], "volunteer")

    def test_login_wrong_password(self):
        make_user("vasya")
        resp = APIClient().post("/api/login/", {"login": "vasya", "password": "wrong"}, format="json")
        self.assertEqual(resp.status_code, 400)

    def test_profile_requires_auth(self):
        self.assertEqual(APIClient().get("/api/profile/").status_code, 401)


class ActivitySubmissionTests(TestCase):
    def setUp(self):
        AppSettings.objects.create(is_points_submission_open=True)
        self.task = ActivityTask.objects.create(title="Уборка парка", points=Decimal("5"))
        self.volunteer = make_user("vol")
        self.curator = make_user("cur", role="curator")
        self.client = APIClient()

    def test_volunteer_cannot_self_approve(self):
        self.client.force_authenticate(self.volunteer)
        resp = self.client.post("/api/activities/", {
            "task": self.task.id, "status": "approved", "points_awarded": "999",
        }, format="json")
        self.assertEqual(resp.status_code, 201, resp.data)

        sub = ActivitySubmission.objects.get()
        self.assertEqual(sub.status, "pending")
        self.assertIsNone(sub.points_awarded)
        self.volunteer.refresh_from_db()
        self.assertEqual(self.volunteer.point, 0)

    def test_volunteer_cannot_change_status_on_update(self):
        sub = ActivitySubmission.objects.create(volunteer=self.volunteer, task=self.task)
        self.client.force_authenticate(self.volunteer)
        resp = self.client.patch(f"/api/activities/{sub.id}/", {
            "status": "approved", "points_awarded": "100", "description": "Сделал",
        }, format="json")
        self.assertEqual(resp.status_code, 200, resp.data)

        sub.refresh_from_db()
        self.assertEqual(sub.status, "pending")
        self.assertIsNone(sub.points_awarded)
        self.assertEqual(sub.description, "Сделал")

    def test_reviewer_can_approve_and_points_are_counted(self):
        sub = ActivitySubmission.objects.create(volunteer=self.volunteer, task=self.task, quantity=2)
        self.client.force_authenticate(self.curator)
        resp = self.client.patch(f"/api/activities/{sub.id}/", {"status": "approved"}, format="json")
        self.assertEqual(resp.status_code, 200, resp.data)

        self.volunteer.refresh_from_db()
        self.assertEqual(self.volunteer.point, Decimal("10"))

    def test_submissions_closed(self):
        AppSettings.objects.update(is_points_submission_open=False)
        self.client.force_authenticate(self.volunteer)
        resp = self.client.post("/api/activities/", {"task": self.task.id}, format="json")
        self.assertEqual(resp.status_code, 403)

    def test_volunteer_sees_only_own_submissions(self):
        other = make_user("other")
        ActivitySubmission.objects.create(volunteer=other, task=self.task)
        ActivitySubmission.objects.create(volunteer=self.volunteer, task=self.task)
        self.client.force_authenticate(self.volunteer)
        resp = self.client.get("/api/activities/")
        self.assertEqual(resp.status_code, 200)
        results = resp.data["results"] if isinstance(resp.data, dict) else resp.data
        self.assertEqual(len(results), 1)


class VolunteerViewSetTests(TestCase):
    def setUp(self):
        self.leader = make_user("leader")
        self.direction = VolunteerDirection.objects.create(name="Экология")
        Command.objects.create(title="Команда", slug="team", leader=self.leader, direction=self.direction)
        self.victim = make_user("victim")
        self.admin = make_user("boss", role="admin")
        self.client = APIClient()

    def test_team_leader_cannot_delete_or_edit_others(self):
        self.client.force_authenticate(self.leader)
        self.assertEqual(self.client.delete(f"/api/volunteers/{self.victim.id}/").status_code, 403)
        resp = self.client.patch(f"/api/volunteers/{self.victim.id}/", {"name": "Взлом"}, format="json")
        self.assertEqual(resp.status_code, 403)
        self.assertTrue(Volunteer.objects.filter(id=self.victim.id).exists())

    def test_volunteer_can_edit_self(self):
        self.client.force_authenticate(self.victim)
        resp = self.client.patch(f"/api/volunteers/{self.victim.id}/", {"name": "Новое имя"}, format="json")
        self.assertEqual(resp.status_code, 200)

    def test_role_is_read_only(self):
        self.client.force_authenticate(self.victim)
        self.client.patch(f"/api/volunteers/{self.victim.id}/", {"role": "admin"}, format="json")
        self.victim.refresh_from_db()
        self.assertEqual(self.victim.role, "volunteer")

    def test_admin_can_delete(self):
        self.client.force_authenticate(self.admin)
        self.assertEqual(self.client.delete(f"/api/volunteers/{self.victim.id}/").status_code, 204)


class DirectionPermissionsTests(TestCase):
    def test_volunteer_cannot_create_direction(self):
        client = APIClient()
        client.force_authenticate(make_user("vol"))
        resp = client.post("/api/volunteer-directions/", {"name": "Хак"}, format="json")
        self.assertEqual(resp.status_code, 403)

    def test_anyone_can_list_directions(self):
        VolunteerDirection.objects.create(name="Экология")
        self.assertEqual(APIClient().get("/api/volunteer-directions/").status_code, 200)


class AIChatTests(TestCase):
    def setUp(self):
        cache.clear()

    def test_empty_message_rejected(self):
        resp = APIClient().post("/api/chat/", {"message": "", "session_id": "s1"}, format="json")
        self.assertEqual(resp.status_code, 400)

    def test_too_long_message_rejected(self):
        resp = APIClient().post("/api/chat/", {"message": "a" * 5000, "session_id": "s1"}, format="json")
        self.assertEqual(resp.status_code, 400)

    def test_errors_are_not_leaked(self):
        with mock.patch("users.views._load_rules_documents", side_effect=RuntimeError("secret path /app/x")), \
                self.assertLogs("users.views", level="ERROR"):
            resp = APIClient().post("/api/chat/", {"message": "Привет", "session_id": "s1"}, format="json")
        self.assertEqual(resp.status_code, 500)
        self.assertNotIn("secret", str(resp.data))

    def test_throttled(self):
        with mock.patch.object(AIChatThrottle, "THROTTLE_RATES", {"ai_chat": "2/hour"}):
            client = APIClient()
            codes = [
                client.post("/api/chat/", {"message": "", "session_id": "s1"}, format="json").status_code
                for _ in range(3)
            ]
        self.assertEqual(codes[-1], 429)


class PublicEndpointsTests(TestCase):
    def test_app_settings_public(self):
        self.assertEqual(APIClient().get("/api/settings/").status_code, 200)

    def test_removed_broken_pdf_endpoints(self):
        # Раньше эти адреса отдавали ФИО и телефоны без авторизации и падали с 500
        self.assertEqual(APIClient().get("/api/download/interviews/").status_code, 404)
