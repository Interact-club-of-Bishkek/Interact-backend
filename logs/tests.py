from decimal import Decimal

from django.db.models.fields.files import FieldFile
from django.test import TestCase
from rest_framework.test import APIClient

from directions.models import VolunteerDirection
from logs.models import ActionLog
from logs.views import split_diff
from users.models import ActivitySubmission, ActivityTask, AppSettings, Volunteer


def make_user(login, **extra):
    user = Volunteer.objects.create_user(login=login, password="x12345678")
    if extra:
        Volunteer.objects.filter(pk=user.pk).update(**extra)
        user.refresh_from_db()
    return user


class LogsPageAccessTests(TestCase):
    def test_only_superuser(self):
        self.assertEqual(self.client.get("/admin/logs/").status_code, 302)  # гость → вход
        staff = make_user("staff", is_staff=True, role="admin")
        self.client.force_login(staff)
        self.assertEqual(self.client.get("/admin/logs/").status_code, 403)
        boss = make_user("boss", is_staff=True, is_superuser=True, role="admin")
        self.client.force_login(boss)
        resp = self.client.get("/admin/logs/")
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Журнал изменений")

    def test_old_address_redirects(self):
        resp = self.client.get("/logs/")
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(resp["Location"], "/admin/logs/")

    def test_page_views_are_not_logged(self):
        boss = make_user("boss", is_staff=True, is_superuser=True, role="admin")
        self.client.force_login(boss)
        self.client.get("/admin/")
        self.client.get("/admin/logs/")
        self.assertEqual(ActionLog.objects.count(), 0)


class AuditRecordingTests(TestCase):
    def setUp(self):
        self.boss = make_user("boss", is_staff=True, is_superuser=True, role="admin", name="Главный")
        self.vol = make_user("vol", name="Старое Имя")
        self.client.force_login(self.boss)

    def last(self):
        return ActionLog.objects.order_by("-id").first()

    def test_admin_edit_records_old_and_new(self):
        page = self.client.get(f"/admin/users/volunteer/{self.vol.pk}/change/")
        self.assertEqual(page.status_code, 200)
        form = page.context["adminform"].form
        data = {}
        for name, field in form.fields.items():
            value = form.initial.get(name, field.initial)
            if value is None or isinstance(value, FieldFile):
                continue
            if isinstance(value, (list, tuple)):
                data[name] = [getattr(v, "pk", v) for v in value]
            elif hasattr(value, "pk"):
                data[name] = value.pk
            elif isinstance(value, bool):
                if value:
                    data[name] = "on"
            else:
                data[name] = value
        data["name"] = "Новое Имя"
        # inline-формы: берём management-данные со страницы
        for fs in page.context["inline_admin_formsets"]:
            mgmt = fs.formset.management_form
            for name in mgmt.fields:
                data[f"{fs.formset.prefix}-{name}"] = mgmt.initial.get(name, 0) if name != "TOTAL_FORMS" else 0
            data[f"{fs.formset.prefix}-INITIAL_FORMS"] = 0
        resp = self.client.post(f"/admin/users/volunteer/{self.vol.pk}/change/", data)
        self.assertIn(resp.status_code, (200, 302))
        log = ActionLog.objects.filter(action="update", model_label="users.volunteer").first()
        self.assertIsNotNone(log, getattr(resp, "context", None) and resp.context.get("errors"))
        changes = log.get_changes()
        self.assertEqual(changes["name"]["old"], "Старое Имя")
        self.assertEqual(changes["name"]["new"], "Новое Имя")
        self.assertEqual(log.source, "admin")
        self.assertEqual(log.user, self.boss)

    def test_site_change_by_volunteer(self):
        api = APIClient()
        api.force_authenticate(self.vol)
        resp = api.patch("/api/profile/", {"name": "Через сайт"}, format="json")
        self.assertEqual(resp.status_code, 200)
        log = self.last()
        self.assertEqual(log.user, self.vol)
        self.assertEqual(log.source, "site")
        self.assertEqual(log.get_changes()["name"], {"label": "ФИО", "old": "Старое Имя", "new": "Через сайт"})

    def test_create_m2m_merge_and_delete(self):
        direction = VolunteerDirection.objects.create(name="Экология")  # вне запроса — не пишется
        self.assertEqual(ActionLog.objects.count(), 0)
        api = APIClient()
        api.force_authenticate(self.vol)
        resp = api.patch("/api/profile/", {"direction": [direction.pk], "name": "Имя 2"}, format="json")
        self.assertEqual(resp.status_code, 200, resp.data)
        logs = ActionLog.objects.filter(model_label="users.volunteer")
        self.assertEqual(logs.count(), 1)  # поле и направления склеены в одну запись
        changes = logs.first().get_changes()
        self.assertEqual(changes["direction"]["new"], "Экология")
        self.assertIn("name", changes)

    def test_password_is_masked(self):
        api = APIClient()
        resp = api.post("/api/register/", {"login": "newbie", "password": "Secret-Pass-1",
                                           "email": "n@example.com"}, format="json")
        self.assertEqual(resp.status_code, 201)
        log = ActionLog.objects.get(model_label="users.volunteer", action="create")
        self.assertEqual(log.user_repr, "Гость")
        self.assertNotIn("Secret-Pass-1", log.changes)
        self.assertNotIn("pbkdf2", log.changes)

    def test_president_deactivation_is_logged(self):
        pres = make_user("pres", role="president")
        api = APIClient()
        api.force_authenticate(pres)
        api.patch(f"/api/president/volunteers/{self.vol.pk}/", {"is_active": False}, format="json")
        log = self.last()
        self.assertEqual(log.user, pres)
        self.assertEqual(log.get_changes()["is_active"]["old"], "Да")
        self.assertEqual(log.get_changes()["is_active"]["new"], "Нет")

    def test_approve_all_recalculates_points_and_logs(self):
        AppSettings.objects.create(is_points_submission_open=True)
        task = ActivityTask.objects.create(title="Уборка", points=Decimal("5"))
        sub = ActivitySubmission.objects.create(volunteer=self.vol, task=task, quantity=2)
        api = APIClient()
        api.force_authenticate(self.boss)
        resp = api.post("/api/curator/submissions/approve_all/")
        self.assertEqual(resp.status_code, 200)
        self.vol.refresh_from_db()
        self.assertEqual(self.vol.point, Decimal("10"))
        log = ActionLog.objects.get(model_label="users.activitysubmission", object_id=sub.pk)
        self.assertEqual(log.get_changes()["status"]["new"], "Принято")
        # в журнале видно, чей это отчёт и за какое задание
        self.assertIn(self.vol.name, log.object_repr)
        self.assertIn("Уборка", log.object_repr)


class SplitDiffTests(TestCase):
    def test_multiline(self):
        rows = split_diff("a\nb\nc", "a\nB\nc\nd")
        kinds = [r["kind"] for r in rows]
        self.assertEqual(kinds, ["same", "change", "same", "add"])
        self.assertIn("hl-del", rows[1]["old"])
        self.assertIn("hl-add", rows[1]["new"])

    def test_escapes_html(self):
        rows = split_diff("<b>x</b>", "<i>y</i>")
        self.assertNotIn("<b>", rows[0]["old"])


class AdminChangesPageTests(TestCase):
    def test_staff_sees_only_admin_changes(self):
        staff = make_user("staff", is_staff=True, role="curator")
        ActionLog.objects.create(action="update", model_name="проект", source="admin",
                                 object_repr="Из админки", changes="{}")
        ActionLog.objects.create(action="update", model_name="проект", source="site",
                                 object_repr="С сайта", changes="{}")
        self.assertEqual(self.client.get("/admin/admin-changes/").status_code, 302)
        self.client.force_login(staff)
        resp = self.client.get("/admin/admin-changes/")
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Из админки")
        self.assertNotContains(resp, "С сайта")
        self.assertEqual(self.client.get("/admin/logs/").status_code, 403)

    def test_volunteer_without_admin_access_cannot_open(self):
        self.client.force_login(make_user("vol"))
        self.assertEqual(self.client.get("/admin/admin-changes/").status_code, 302)
