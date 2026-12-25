from django.contrib.admin.sites import site
from django.test import TestCase
from rest_framework.test import APIClient

from directions.models import VolunteerDirection
from ideas.models import Idea
from logs.models import ActionLog
from notifications.models import Notification
from users.models import Volunteer


class IdeasTests(TestCase):
    url = "/api/ideas/"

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

    def suggest(self, person, **extra):
        return self.api(person).post(self.url, {"title": "Поход", **extra}, format="json")

    def test_only_club_members(self):
        self.assertEqual(self.api(None).get(self.url).status_code, 401)
        newcomer = self.person("new")
        self.assertEqual(self.api(newcomer).get(self.url).status_code, 403)
        self.assertEqual(self.suggest(newcomer).status_code, 403)
        self.assertEqual(self.suggest(self.person("cur", role="curator")).status_code, 201)

    def test_suggest_and_vote(self):
        idea = self.suggest(self.anna, text="В горы", status="done", reply="Да").json()
        self.assertEqual((idea["author"], idea["status"], idea["reply"], idea["mine"]), ("Anna", "new", "", True))
        vote = f"{self.url}{idea['id']}/vote/"
        for _ in range(2):  # второй голос не засчитывается
            data = self.api(self.bek).post(vote, {"voted": True}, format="json").json()
        self.assertEqual((data["votes"], data["voted"], data["mine"]), (1, True, False))
        self.assertEqual(self.api(self.anna).get(self.url).json()[0]["votes"], 1)
        data = self.api(self.bek).post(vote, {"voted": False}, format="json").json()
        self.assertEqual((data["votes"], data["voted"]), (0, False))

    def test_anonymous_author_is_hidden_from_everyone(self):
        # Настоящий вход, а не force_authenticate: журнал изменений видит того же пользователя
        client = APIClient()
        token = client.post("/api/login/", {"login": "anna", "password": "x12345678"}, format="json").json()["access"]
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
        response = client.post(self.url, {"title": "Секрет", "is_anonymous": True}, format="json")
        self.assertEqual(response.status_code, 201)
        for person in (self.bek, self.president):
            idea = self.api(person).get(self.url).json()[0]
            self.assertEqual((idea["author"], idea["mine"]), (None, False))
            self.assertNotIn("anna", str(idea).lower())
        self.assertFalse(ActionLog.objects.filter(model_label__startswith="ideas").exists())
        admin = site.get_model_admin(Idea)
        self.assertEqual(admin.shown_author(Idea.objects.get()), "Анонимно")
        self.assertNotIn("author", admin.fields)

    def test_private_idea_is_for_president(self):
        idea = self.suggest(self.anna, is_private=True).json()
        self.assertEqual(self.api(self.bek).get(self.url).json(), [])
        self.assertEqual(self.api(self.bek).post(f"{self.url}{idea['id']}/vote/", {"voted": True}).status_code, 404)
        self.assertEqual(len(self.api(self.anna).get(self.url).json()), 1)
        self.assertEqual(len(self.api(self.president).get(self.url).json()), 1)

    def test_president_replies_and_author_is_notified(self):
        idea = self.suggest(self.anna, is_anonymous=True).json()
        url = f"{self.url}{idea['id']}/reply/"
        body = {"status": "accepted", "reply": "Идём в мае"}
        self.assertEqual(self.api(self.bek).post(url, body, format="json").status_code, 403)
        for _ in range(2):  # повторное сохранение без изменений не шлёт второе уведомление
            self.assertEqual(self.api(self.president).post(url, body, format="json").json()["status"], "accepted")
        note = Notification.objects.get()
        self.assertEqual((note.volunteer, note.title, note.text),
                         (self.anna, "Ваша идея: Поход", "Берём в работу. Идём в мае"))
        self.assertEqual(self.api(self.president).post(url, {"status": "x"}, format="json").status_code, 400)

    def test_delete(self):
        first, second = self.suggest(self.anna).json()["id"], self.suggest(self.anna).json()["id"]
        self.assertEqual(self.api(self.bek).delete(f"{self.url}{first}/").status_code, 403)
        self.assertEqual(self.api(self.anna).delete(f"{self.url}{first}/").status_code, 204)
        Idea.objects.update(status="review")
        self.assertEqual(self.api(self.anna).delete(f"{self.url}{second}/").status_code, 400)
        self.assertEqual(self.api(self.president).delete(f"{self.url}{second}/").status_code, 204)

    def test_daily_limit(self):
        self.assertEqual([self.suggest(self.anna).status_code for _ in range(6)], [201] * 5 + [400])
