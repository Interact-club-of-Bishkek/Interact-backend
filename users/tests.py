from decimal import Decimal
from unittest import mock

from django.core.cache import cache
from django.test import TestCase
from rest_framework.test import APIClient

from commands.models import Command
from directions.models import VolunteerDirection
from users import ai_client
from users.models import ActivitySubmission, ActivityTask, AppSettings, Volunteer
from users.views import AIChatThrottle


def make_user(login, role="volunteer", **extra):
    return Volunteer.objects.create_user(login=login, password="pass12345", role=role, **extra)


class AuthTests(TestCase):
    def test_register_and_login(self):
        client = APIClient()
        resp = client.post("/api/register/", {"login": "newbie", "password": "pass12345",
                                               "email": "Newbie@Example.com"}, format="json")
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

    def test_admin_delete_only_deactivates(self):
        self.client.force_authenticate(self.admin)
        self.assertEqual(self.client.delete(f"/api/volunteers/{self.victim.id}/").status_code, 204)
        self.victim.refresh_from_db()
        self.assertFalse(self.victim.is_active)

    def test_admin_cannot_deactivate_self(self):
        self.client.force_authenticate(self.admin)
        self.assertEqual(self.client.delete(f"/api/volunteers/{self.admin.id}/").status_code, 403)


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

    def test_not_configured(self):
        with mock.patch.dict("os.environ", {"AI_API_KEY": ""}), self.assertLogs("users.views", level="WARNING"):
            resp = APIClient().post("/api/chat/", {"message": "Привет", "session_id": "s1"}, format="json")
        self.assertEqual(resp.status_code, 503)

    def test_answer_from_model(self):
        fake = mock.Mock(status_code=200)
        fake.json.return_value = {"choices": [{"message": {"content": "Привет! 😊"}}]}
        with mock.patch.dict("os.environ", {"AI_API_KEY": "k", "AI_MODEL": "m"}), \
                mock.patch("users.views._load_rules_documents", return_value=[]), \
                mock.patch("users.ai_client.requests.post", return_value=fake) as post:
            resp = APIClient().post("/api/chat/", {"message": "Кто президент?", "session_id": "s1"}, format="json")
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual(resp.data["answer"], "Привет! 😊")
        body = post.call_args.kwargs["json"]
        self.assertEqual(body["model"], "m")
        self.assertEqual(body["max_tokens"], ai_client.MAX_TOKENS)
        self.assertIn("лаконично", body["messages"][0]["content"])
        self.assertIn("Кто президент?", body["messages"][1]["content"])
        self.assertTrue(post.call_args.args[0].endswith("/chat/completions"))

    def test_service_error_is_hidden(self):
        fake = mock.Mock(status_code=429, text="rate limited")
        with mock.patch.dict("os.environ", {"AI_API_KEY": "k"}), \
                mock.patch("users.views._load_rules_documents", return_value=[]), \
                mock.patch("users.ai_client.requests.post", return_value=fake), \
                self.assertLogs("users.views", level="ERROR"):
            resp = APIClient().post("/api/chat/", {"message": "Привет", "session_id": "s1"}, format="json")
        self.assertEqual(resp.status_code, 500)
        self.assertNotIn("rate", str(resp.data))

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


class PointsCalculationTests(TestCase):
    """Баллы волонтёра (Volunteer.point) должны совпадать с суммой принятых отчётов."""

    def setUp(self):
        AppSettings.objects.create(is_points_submission_open=True)
        self.task = ActivityTask.objects.create(title="Раздача листовок", points=Decimal("2"))
        self.direction = VolunteerDirection.objects.create(name="Медиа")
        self.leader = make_user("leader")
        self.command = Command.objects.create(title="Медиа", slug="media", leader=self.leader, direction=self.direction)
        self.volunteer = make_user("vol")
        self.client = APIClient()

    def points(self):
        self.volunteer.refresh_from_db()
        return self.volunteer.point

    def submit(self, **extra):
        return ActivitySubmission.objects.create(
            volunteer=self.volunteer, task=self.task, command=self.command, **extra
        )

    def test_approve_all_updates_points(self):
        self.submit(quantity=3)
        self.submit()
        self.client.force_authenticate(self.leader)
        resp = self.client.post("/api/curator/submissions/approve_all/")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(self.points(), Decimal("8"))

    def test_changing_points_of_approved_report_updates_total(self):
        sub = self.submit(status="approved")
        self.assertEqual(self.points(), Decimal("2"))
        self.client.force_authenticate(self.leader)
        resp = self.client.patch(
            f"/api/curator/submissions/{sub.id}/", {"status": "approved", "points_awarded": "5"}, format="json"
        )
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual(self.points(), Decimal("5"))

    def test_bulk_delete_updates_points(self):
        self.submit(status="approved")
        ActivitySubmission.objects.filter(volunteer=self.volunteer).delete()
        self.assertEqual(self.points(), Decimal("0"))

    def test_admin_bulk_actions_update_points(self):
        from django.contrib.admin.sites import site
        from django.test import RequestFactory

        self.submit()
        admin_user = make_user("root", role="admin", is_superuser=True, is_staff=True)
        model_admin = site._registry[ActivitySubmission]
        request = RequestFactory().post("/")
        request.user = admin_user
        model_admin.approve_selected(request, ActivitySubmission.objects.all())
        self.assertEqual(self.points(), Decimal("2"))

    def test_list_total_not_multiplied_by_yellow_cards(self):
        from users.models import YellowCard

        self.submit(status="approved", quantity=5)  # 10 баллов
        YellowCard.objects.create(volunteer=self.volunteer, issued_by=self.leader)
        YellowCard.objects.create(volunteer=self.volunteer, issued_by=self.leader)

        self.client.force_authenticate(self.leader)
        resp = self.client.get("/api/list/")
        row = next(v for v in resp.data if v["id"] == self.volunteer.id)
        self.assertEqual(Decimal(row["calculated_total"]), Decimal("10"))
        self.assertEqual(Decimal(row["local_points"]), Decimal("10"))
        self.assertEqual(row["yellow_card_count"], 2)

    def test_manual_bonus_survives_recalculation(self):
        admin_user = make_user("root", role="admin", is_superuser=True, is_staff=True)
        self.client.force_login(admin_user)
        resp = self.client.post("/api/update-points/", {"id": self.volunteer.id, "points": 7}, format="json")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(self.points(), Decimal("7"))

        self.submit(status="approved")  # любой следующий пересчёт
        self.assertEqual(self.points(), Decimal("9"))


class RecalcPointsCommandTests(TestCase):
    def test_fixes_stale_points(self):
        from io import StringIO

        from django.core.management import call_command

        task = ActivityTask.objects.create(title="Задание", points=Decimal("3"))
        volunteer = make_user("vol")
        ActivitySubmission.objects.create(volunteer=volunteer, task=task, status="approved")
        Volunteer.objects.filter(id=volunteer.id).update(point=Decimal("100"))  # «сломанные» данные

        out = StringIO()
        call_command("recalc_points", stdout=out)
        volunteer.refresh_from_db()
        self.assertEqual(volunteer.point, Decimal("3"))
        self.assertIn("100", out.getvalue())
