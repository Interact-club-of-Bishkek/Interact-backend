from django.contrib.admin.sites import site
from django.test import RequestFactory, TestCase
from rest_framework.test import APIClient

from users.admin import VolunteerAdmin
from users.models import AppSettings, Volunteer


def make_user(login, role="volunteer", **extra):
    user = Volunteer.objects.create_user(login=login, password="x12345678")
    Volunteer.objects.filter(pk=user.pk).update(role=role, **extra)
    user.refresh_from_db()
    return user


class PresidentSettingsTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.president = make_user("pres", role="president")

    def test_volunteer_forbidden(self):
        self.client.force_authenticate(make_user("vol"))
        self.assertEqual(self.client.get("/api/president/settings/").status_code, 403)
        self.assertEqual(self.client.patch("/api/president/settings/", {"is_registration_open": False},
                                           format="json").status_code, 403)

    def test_president_toggles_registration(self):
        self.client.force_authenticate(self.president)
        resp = self.client.patch("/api/president/settings/", {"is_registration_open": False}, format="json")
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(AppSettings.get_settings().is_registration_open)

    def test_rejects_unknown_and_non_bool(self):
        self.client.force_authenticate(self.president)
        self.assertEqual(self.client.patch("/api/president/settings/", {"hack": True}, format="json").status_code, 400)
        self.assertEqual(self.client.patch("/api/president/settings/", {"is_registration_open": "no"},
                                           format="json").status_code, 400)


class PresidentVolunteerTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.president = make_user("pres", role="president")
        self.vol = make_user("vol", name="Айбек Тестов")
        self.admin = make_user("adm", role="admin")
        self.client.force_authenticate(self.president)

    def test_list_and_search(self):
        resp = self.client.get("/api/president/volunteers/?q=айбек")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual([r["login"] for r in resp.data["results"]], ["vol"])
        self.assertNotIn("visible_password", resp.data["results"][0])

    def test_deactivate_and_filter(self):
        resp = self.client.patch(f"/api/president/volunteers/{self.vol.id}/", {"is_active": False}, format="json")
        self.assertEqual(resp.status_code, 200)
        self.vol.refresh_from_db()
        self.assertFalse(self.vol.is_active)
        active = self.client.get("/api/president/volunteers/?status=active").data["results"]
        self.assertNotIn("vol", [r["login"] for r in active])
        inactive = self.client.get("/api/president/volunteers/?status=inactive").data["results"]
        self.assertEqual([r["login"] for r in inactive], ["vol"])

    def test_change_role(self):
        resp = self.client.patch(f"/api/president/volunteers/{self.vol.id}/", {"role": "curator"}, format="json")
        self.assertEqual(resp.status_code, 200)
        self.vol.refresh_from_db()
        self.assertEqual(self.vol.role, "curator")

    def test_president_cannot_touch_admins(self):
        resp = self.client.patch(f"/api/president/volunteers/{self.admin.id}/", {"is_active": False}, format="json")
        self.assertEqual(resp.status_code, 403)
        resp = self.client.patch(f"/api/president/volunteers/{self.vol.id}/", {"role": "admin"}, format="json")
        self.assertEqual(resp.status_code, 403)

    def test_cannot_change_self(self):
        resp = self.client.patch(f"/api/president/volunteers/{self.president.id}/", {"is_active": False},
                                 format="json")
        self.assertEqual(resp.status_code, 400)

    def test_curator_forbidden(self):
        self.client.force_authenticate(make_user("cur", role="curator"))
        self.assertEqual(self.client.get("/api/president/volunteers/").status_code, 403)

    def test_deactivated_user_cannot_log_in(self):
        self.client.patch(f"/api/president/volunteers/{self.vol.id}/", {"is_active": False}, format="json")
        resp = APIClient().post("/api/login/", {"login": "vol", "password": "x12345678"}, format="json")
        self.assertEqual(resp.status_code, 400)


class VolunteerAdminSoftDeleteTests(TestCase):
    def test_actions_and_delete_permission(self):
        staff = make_user("staff", role="admin", is_staff=True)
        superuser = make_user("root", role="admin", is_staff=True, is_superuser=True)
        vol = make_user("vol")
        admin = VolunteerAdmin(Volunteer, site)
        request = RequestFactory().post("/")
        request.user = staff
        request._messages = type("M", (), {"add": lambda *a, **k: None})()
        self.assertFalse(admin.has_delete_permission(request))
        admin.deactivate_selected(request, Volunteer.objects.filter(pk__in=[vol.pk, staff.pk]))
        vol.refresh_from_db()
        staff.refresh_from_db()
        self.assertFalse(vol.is_active)
        self.assertTrue(staff.is_active)  # себя отключить нельзя
        admin.activate_selected(request, Volunteer.objects.filter(pk=vol.pk))
        vol.refresh_from_db()
        self.assertTrue(vol.is_active)
        request.user = superuser
        self.assertTrue(admin.has_delete_permission(request))
