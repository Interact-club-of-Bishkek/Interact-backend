from django.test import TestCase
from rest_framework.test import APIClient

from directions.models import VolunteerDirection
from leaving.models import LeavingForm
from logs.models import ActionLog
from notifications.models import Notification
from users.models import Volunteer


class LeavingTests(TestCase):
    url = "/api/leaving/"

    def setUp(self):
        self.sport = VolunteerDirection.objects.create(name="Спорт")
        self.anna = self.person("anna", self.sport)
        self.president = self.person("boss", role="president")

    def person(self, login, *directions, role="volunteer", **extra):
        person = Volunteer.objects.create_user(login=login, password="x12345678", name=login.title(), role=role, **extra)
        person.direction.set(directions)
        return person

    def api(self, person):
        client = APIClient()
        client.force_authenticate(person)
        return client

    def write(self, person, **extra):
        return self.api(person).post(self.url, {"reason": "time", "text": "Экзамены", **extra}, format="json")

    def decide(self, person, form, status):
        return self.api(person).post(f"{self.url}{form.pk}/decision/", {"status": status}, format="json")

    def test_only_members_can_write(self):
        self.assertEqual(self.api(None).get(self.url).status_code, 401)
        self.assertEqual(self.write(self.person("new")).status_code, 403)  # зарегистрирован, но не принят
        self.assertEqual(self.write(self.president).status_code, 403)
        self.assertEqual(self.write(self.person("cur", role="curator")).status_code, 201)

    def test_form_needs_reason_and_text(self):
        self.assertEqual(self.write(self.anna, text="  ").status_code, 400)
        self.assertEqual(self.write(self.anna, reason="x").status_code, 400)
        self.assertFalse(LeavingForm.objects.exists())

    def test_writing_disables_nothing_and_can_be_withdrawn(self):
        self.assertEqual(self.write(self.anna, status="left").json()["form"]["status"], "new")
        self.assertEqual(self.write(self.anna).status_code, 400)  # вторая открытая анкета
        self.anna.refresh_from_db()
        self.assertTrue(self.anna.is_active)
        self.assertEqual(self.api(self.anna).get(self.url).json()["form"]["text"], "Экзамены")
        self.assertEqual(self.api(self.anna).delete(self.url).status_code, 204)
        self.assertIsNone(self.api(self.anna).get(self.url).json()["form"])
        self.assertEqual(self.write(self.anna).status_code, 201)

    def test_reasons_are_only_for_the_president(self):
        self.write(self.anna)
        form = LeavingForm.objects.get()
        for person in (self.anna, self.person("cur", role="curator"), self.person("lead", self.sport, role="teamlead")):
            self.assertEqual(self.api(person).get(f"{self.url}all/").status_code, 403)
            self.assertEqual(self.decide(person, form, "left").status_code, 403)
        item = self.api(self.president).get(f"{self.url}all/").json()["items"][0]
        self.assertEqual((item["name"], item["directions"], item["text"]), ("Anna", ["Спорт"], "Экзамены"))

    def test_left_disables_login_and_keeps_the_form(self):
        self.write(self.anna)
        form = LeavingForm.objects.get()
        self.assertEqual(self.decide(self.president, form, "x").status_code, 400)
        self.assertEqual(self.decide(self.president, form, "left").json()["status"], "left")
        self.anna.refresh_from_db()
        self.assertFalse(self.anna.is_active)
        self.assertEqual(self.decide(self.president, form, "stayed").status_code, 400)
        self.assertEqual(LeavingForm.objects.get().status, "left")

    def test_stayed_keeps_login_and_tells_the_volunteer(self):
        self.write(self.anna)
        self.decide(self.president, LeavingForm.objects.get(), "stayed")
        self.anna.refresh_from_db()
        self.assertTrue(self.anna.is_active)
        self.assertEqual(Notification.objects.get().volunteer, self.anna)
        self.assertIsNone(self.api(self.anna).get(self.url).json()["form"])

    def test_administrator_is_never_disabled_here(self):
        self.write(self.anna)
        Volunteer.objects.filter(pk=self.anna.pk).update(role="admin")
        self.assertEqual(self.decide(self.president, LeavingForm.objects.get(), "left").status_code, 403)
        self.anna.refresh_from_db()
        self.assertTrue(self.anna.is_active)
        self.assertEqual(LeavingForm.objects.get().status, "new")

    def test_reason_counts_skip_those_who_stayed(self):
        for number, status in enumerate(("left", "new", "stayed")):
            person = self.person(f"v{number}", self.sport)
            LeavingForm.objects.create(volunteer=person, reason="moving", text="Уезжаю", status=status)
        LeavingForm.objects.create(volunteer=self.anna, reason="time", text="Учёба")
        reasons = self.api(self.president).get(f"{self.url}all/").json()["reasons"]
        self.assertEqual(reasons[:2], [{"key": "moving", "count": 2}, {"key": "time", "count": 1}])

    def test_reason_stays_out_of_the_change_log(self):
        # Настоящий вход: журнал изменений видит того же пользователя
        def login(name):
            client = APIClient()
            token = client.post("/api/login/", {"login": name, "password": "x12345678"}, format="json").json()["access"]
            client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
            return client
        login("anna").post(self.url, {"reason": "people", "text": "Секрет"}, format="json")
        login("boss").post(f"{self.url}{LeavingForm.objects.get().pk}/decision/", {"status": "left"}, format="json")
        self.assertFalse(ActionLog.objects.filter(model_label__startswith="leaving").exists())
        self.assertTrue(ActionLog.objects.filter(model_label="users.volunteer", object_id=self.anna.pk).exists())
