from django.contrib.admin.sites import site
from django.test import TestCase
from rest_framework.test import APIClient

from directions.models import VolunteerDirection
from feedback.models import Appeal
from logs.models import ActionLog
from notifications.models import Notification
from users.models import Volunteer


class FeedbackTests(TestCase):
    url = "/api/feedback/"

    def setUp(self):
        self.sport = VolunteerDirection.objects.create(name="Спорт")
        self.anna = self.person("anna", self.sport)
        self.bek = self.person("bek", self.sport)
        self.president = self.person("boss", role="president")

    def person(self, login, *directions, role="volunteer"):
        person = Volunteer.objects.create_user(login=login, password="x12345678", name=login.title(), role=role)
        person.direction.set(directions)
        return person

    def api(self, person):
        client = APIClient()
        client.force_authenticate(person)
        return client

    def write(self, person, **extra):
        return self.api(person).post(self.url, {"kind": "complaint", "title": "Шумно", **extra}, format="json")

    def test_only_club_members(self):
        self.assertEqual(self.api(None).get(self.url).status_code, 401)
        newcomer = self.person("new")
        self.assertEqual(self.api(newcomer).get(self.url).status_code, 403)
        self.assertEqual(self.write(newcomer).status_code, 403)
        self.assertEqual(self.write(self.person("cur", role="curator")).status_code, 201)

    def test_only_author_and_president_see_it(self):
        appeal = self.write(self.anna, status="done", reply="Да").json()
        self.assertEqual((appeal["kind"], appeal["author"], appeal["status"], appeal["reply"]), ("complaint", "Anna", "new", ""))
        curator = self.person("cur", role="curator")
        for person, count in ((self.anna, 1), (self.president, 1), (self.bek, 0), (curator, 0)):
            self.assertEqual(len(self.api(person).get(self.url).json()), count)
        self.assertEqual(self.write(self.anna, kind="x").status_code, 400)

    def test_anonymous_author_is_hidden(self):
        # Настоящий вход, а не force_authenticate: журнал изменений видит того же пользователя
        client = APIClient()
        token = client.post("/api/login/", {"login": "anna", "password": "x12345678"}, format="json").json()["access"]
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
        response = client.post(self.url, {"kind": "idea", "title": "Секрет", "is_anonymous": True}, format="json")
        self.assertEqual(response.status_code, 201)
        appeal = self.api(self.president).get(self.url).json()[0]
        self.assertIsNone(appeal["author"])
        self.assertNotIn("anna", str(appeal).lower())
        self.assertFalse(ActionLog.objects.filter(model_label__startswith="feedback").exists())
        admin = site.get_model_admin(Appeal)
        self.assertEqual(admin.shown_author(Appeal.objects.get()), "Анонимно")
        self.assertNotIn("author", admin.fields)

    def test_president_replies_and_author_is_notified(self):
        url = f"{self.url}{self.write(self.anna, is_anonymous=True).json()['id']}/reply/"
        body = {"status": "accepted", "reply": "Поговорим в пятницу"}
        self.assertEqual(self.api(self.anna).post(url, body, format="json").status_code, 403)
        for _ in range(2):  # повторное сохранение без изменений не шлёт второе уведомление
            self.assertEqual(self.api(self.president).post(url, body, format="json").json()["status"], "accepted")
        note = Notification.objects.get()
        self.assertEqual((note.volunteer, note.title, note.text),
                         (self.anna, "Ответ президента: Шумно", "Берём в работу. Поговорим в пятницу"))
        self.assertEqual(self.api(self.president).post(url, {"status": "x"}, format="json").status_code, 400)

    def test_delete(self):
        first, second = self.write(self.anna).json()["id"], self.write(self.anna).json()["id"]
        self.assertEqual(self.api(self.bek).delete(f"{self.url}{first}/").status_code, 404)
        self.assertEqual(self.api(self.anna).delete(f"{self.url}{first}/").status_code, 204)
        Appeal.objects.update(status="review")
        self.assertEqual(self.api(self.anna).delete(f"{self.url}{second}/").status_code, 400)
        self.assertEqual(self.api(self.president).delete(f"{self.url}{second}/").status_code, 204)

    def test_daily_limit(self):
        self.assertEqual([self.write(self.anna).status_code for _ in range(6)], [201] * 5 + [400])
