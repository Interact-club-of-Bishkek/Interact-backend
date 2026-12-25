from datetime import date, timedelta

from challenges.models import Challenge
from notifications.models import Notification
from stats.tests import TODAY, StatsTestCase


class ChallengeTests(StatsTestCase):
    url = "/api/challenges/"

    def client_for(self, person):
        from rest_framework.test import APIClient
        client = APIClient()
        client.force_authenticate(person)
        return client

    def announce(self, person=None, **extra):
        body = {"title": "Чистая неделя", "goal": 5, "ends_on": TODAY + timedelta(days=6), **extra}
        return self.client_for(person or self.president).post(self.url, body, format="json")

    def current(self, person=None):
        return self.get(person or self.anna, f"{self.url}current/").json()["challenge"]

    def test_permissions(self):
        self.assertEqual(self.announce(self.anna).status_code, 403)
        self.assertEqual(self.get(self.anna, self.url).status_code, 403)
        self.assertEqual(self.get(None, f"{self.url}current/").status_code, 401)
        self.assertEqual(self.get(self.person("newcomer"), f"{self.url}current/").status_code, 403)
        self.assertIsNone(self.current())

    def test_any_good_deed_counts(self):
        self.assertEqual(self.announce().status_code, 201)
        self.report(self.anna, quantity=3)  # без задания считаем отчёты, а не количество
        self.report(self.bek, task=self.other_task)
        self.report(self.bek, status="pending")
        self.report(self.bek, points_awarded=-5)
        self.report(self.bek, TODAY - timedelta(days=1))
        data = self.current()
        self.assertEqual((data["done"], data["mine"], data["people"], data["pending"], data["days_left"]), (2, 1, 2, 1, 6))
        self.assertFalse(data["is_completed"])

    def test_task_counts_quantity(self):
        self.announce(task=self.task.pk)
        self.report(self.anna, quantity=3)
        self.report(self.bek, quantity=0)
        self.report(self.bek, task=self.other_task)
        data = self.current()
        self.assertEqual((data["done"], data["top"][0]), (4, {"name": "Anna", "amount": 3}))

    def test_everyone_is_told_about_start_and_win_once(self):
        self.announce(goal=2)
        self.report(self.anna)
        self.current()
        self.report(self.bek)
        for _ in range(2):
            self.assertTrue(self.current()["is_completed"])
        titles = list(Notification.objects.filter(volunteer=self.anna, title__startswith="Челлендж")
                      .order_by("pk").values_list("title", flat=True))
        self.assertEqual(titles, ["Челлендж: Чистая неделя", "Челлендж выполнен: Чистая неделя"])
        self.assertEqual(self.announce().status_code, 201)  # цель достигнута, можно объявить следующий

    def test_one_at_a_time_and_valid_dates(self):
        for bad in ({"goal": 0}, {"ends_on": TODAY - timedelta(days=1)}, {"ends_on": TODAY + timedelta(days=31)}):
            self.assertEqual(self.announce(**bad).status_code, 400)
        first = self.announce().json()["id"]
        self.assertEqual(self.announce().status_code, 400)
        self.assertEqual(self.client_for(self.president).delete(f"{self.url}{first}/").status_code, 204)
        self.assertEqual(self.announce().status_code, 201)

    def test_result_is_shown_for_three_days(self):
        challenge = Challenge.objects.create(title="X", goal=1, starts_on=date(2026, 12, 10), ends_on=TODAY - timedelta(days=3))
        self.assertEqual(self.current()["days_left"], -3)
        Challenge.objects.filter(pk=challenge.pk).update(ends_on=TODAY - timedelta(days=4))
        self.assertIsNone(self.current())
