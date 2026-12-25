from datetime import date
from unittest import mock

from django.test import TestCase
from rest_framework.test import APIClient

from commands.models import Command
from directions.models import VolunteerDirection
from users.models import ActivitySubmission, ActivityTask, Attendance, Volunteer, YellowCard

TODAY = date(2026, 12, 23)


class StatsTestCase(TestCase):
    def setUp(self):
        self.enterContext(mock.patch("stats.services.timezone.localdate", return_value=TODAY))
        self.sport = VolunteerDirection.objects.create(name="Спорт")
        self.media = VolunteerDirection.objects.create(name="Медиа")
        self.task = ActivityTask.objects.create(title="Субботник", title_en="Cleanup", points=5)
        self.other_task = ActivityTask.objects.create(title="Съёмка", points=2)
        self.anna = self.person("anna", self.sport)
        self.bek = self.person("bek", self.media, self.sport)
        self.president = self.person("boss", role="president")

    def person(self, login, *directions, role="volunteer"):
        person = Volunteer.objects.create_user(login=login, password="x12345678", name=login.title(), role=role)
        person.direction.set(directions)
        return person

    def report(self, person, day=TODAY, task=None, status="approved", **extra):
        return ActivitySubmission.objects.create(
            volunteer=person, task=task or self.task, date=day, status=status, **extra)

    def get(self, person, url, **params):
        client = APIClient()
        client.force_authenticate(person)
        return client.get(url, params)


class OverviewTests(StatsTestCase):
    url = "/api/stats/overview/"

    def test_only_management(self):
        curator = self.person("cur", self.sport, role="curator")
        for person in (None, self.anna, curator):
            self.assertIn(self.get(person, self.url).status_code, (401, 403))
            self.assertIn(self.get(person, f"/api/stats/volunteers/{self.anna.pk}/").status_code, (401, 403))

    def test_totals_top_and_directions(self):
        self.report(self.anna, quantity=3)                                  # 15
        self.report(self.anna, date(2026, 2, 1), points_awarded=1)          # 1
        self.report(self.anna, date(2025, 5, 1))                            # прошлый год
        self.report(self.bek)                                               # 5
        self.report(self.bek, status="pending")
        self.report(self.president)                                         # президент не в счёт
        Attendance.objects.create(volunteer=self.anna, direction=self.sport, date=TODAY, status="late")
        Attendance.objects.create(volunteer=self.bek, direction=self.sport, date=TODAY, status="absent")
        Attendance.objects.create(volunteer=self.bek, direction=self.media, date=TODAY, status="excused")

        data = self.get(self.president, self.url).json()
        self.assertEqual(data["totals"], {"volunteers": 2, "active": 2, "points": 21, "reports": 3, "attendance": 50})
        self.assertEqual([(t["name"], t["points"], t["reports"]) for t in data["top"]], [("Anna", 16, 2), ("Bek", 5, 1)])
        self.assertEqual([(d["name"], d["volunteers"], d["points"], d["attendance"]) for d in data["directions"]],
                         [("Спорт", 2, 21, 50), ("Медиа", 1, 5, None)])
        self.assertEqual(len(data["months"]), 12)
        self.assertEqual((data["months"][0], data["months"][-1]),
                         ({"month": "2026-01-01", "points": 0}, {"month": "2026-12-01", "points": 20}))

        self.assertEqual(self.get(self.president, self.url, period="30").json()["totals"]["points"], 20)
        self.assertEqual(self.get(self.president, self.url, period="all").json()["totals"]["points"], 26)
        media = self.get(self.president, self.url, direction=self.media.pk).json()
        self.assertEqual([t["name"] for t in media["top"]], ["Bek"])
        self.assertEqual(media["totals"]["volunteers"], 1)

    def test_curator_belongs_to_own_direction(self):
        curator = self.person("cur", role="curator")
        self.media.responsible = curator
        self.media.save()
        self.report(curator)
        data = self.get(self.president, self.url).json()
        self.assertEqual(data["top"][0]["directions"], ["Медиа"])
        self.assertEqual([(d["name"], d["volunteers"], d["points"]) for d in data["directions"]],
                         [("Медиа", 2, 5), ("Спорт", 2, 0)])

    def test_bad_filters(self):
        self.assertEqual(self.get(self.president, self.url, period="x").status_code, 400)
        self.assertEqual(self.get(self.president, self.url, direction="x").status_code, 400)
        self.assertEqual(self.get(self.president, self.url, direction=999).status_code, 404)


class VolunteerCardTests(StatsTestCase):
    def test_card(self):
        self.report(self.anna, quantity=2, description="Парк")
        self.report(self.bek, quantity=5)
        YellowCard.objects.create(volunteer=self.anna)
        Command.objects.create(title="Дизайн").volunteers.add(self.anna)
        Attendance.objects.create(volunteer=self.anna, direction=self.sport, date=TODAY, status="present")
        data = self.get(self.president, f"/api/stats/volunteers/{self.anna.pk}/").json()
        self.assertEqual((data["points"], data["rank"], data["reports"], data["yellow_cards"]), (10, 2, 1, 1))
        self.assertEqual((data["directions"], data["commands"]), (["Спорт"], ["Дизайн"]))
        self.assertEqual(data["attendance"]["percent"], 100)
        self.assertEqual(data["recent"], [{"title": "Субботник", "date": "2026-12-23", "points": 10, "text": "Парк"}])
        self.assertNotIn("password", str(data).lower())


class StreakTests(StatsTestCase):
    """TODAY — среда, неделя началась 21 декабря."""

    def streak(self, person=None):
        return self.get(person or self.anna, "/api/stats/my-streak/").json()

    def test_requires_sign_in(self):
        self.assertEqual(self.get(None, "/api/stats/my-streak/").status_code, 401)

    def test_weeks_in_a_row(self):
        self.assertEqual((self.streak()["weeks"], self.streak()["best"]), (0, 0))
        self.report(self.anna, date(2026, 12, 20))                      # воскресенье прошлой недели
        self.report(self.anna, date(2026, 12, 7))
        data = self.streak()
        self.assertEqual((data["weeks"], data["done"], data["last_chance"]), (2, False, False))
        self.report(self.anna, status="pending")                        # ждёт проверки, но серию держит
        self.report(self.anna)
        data = self.streak()
        self.assertEqual((data["weeks"], data["done"]), (3, True))
        self.assertEqual(data["recent"], [False] * 5 + [True] * 3)

    def test_one_missed_week_is_forgiven_two_are_not(self):
        self.report(self.anna, date(2026, 12, 9))
        self.report(self.anna, date(2026, 12, 2))
        data = self.streak()
        self.assertEqual((data["weeks"], data["last_chance"]), (2, True))
        self.report(self.bek, date(2026, 12, 2))
        self.report(self.bek, date(2026, 11, 25))
        data = self.streak(self.bek)
        self.assertEqual((data["weeks"], data["best"], data["last_chance"]), (0, 2, False))

    def test_what_counts(self):
        self.report(self.anna, status="rejected")
        self.report(self.anna, points_awarded=-3)
        self.report(self.anna, date(2026, 12, 30))                      # будущее
        Attendance.objects.create(volunteer=self.anna, direction=self.sport, date=TODAY, status="absent")
        self.assertEqual(self.streak()["weeks"], 0)
        Attendance.objects.create(volunteer=self.anna, direction=self.media, date=TODAY, status="late")
        self.assertEqual(self.streak()["weeks"], 1)


class MyYearTests(StatsTestCase):
    url = "/api/stats/my-year/"

    def test_requires_sign_in(self):
        self.assertEqual(self.get(None, self.url).status_code, 401)

    def test_own_year(self):
        for _ in range(2):
            self.report(self.anna, date(2026, 5, 3))
        self.report(self.anna, date(2026, 3, 1), task=self.other_task)
        self.report(self.anna, date(2026, 6, 1), task=self.other_task, points_awarded=-1)  # штраф
        self.report(self.anna, date(2025, 5, 3))
        self.report(self.bek)
        data = self.get(self.anna, self.url).json()
        self.assertEqual((data["year"], data["points"], data["reports"]), (2026, 11, 3))
        self.assertEqual(data["best_month"], "2026-05-01")
        self.assertEqual(data["favourite"], {"title": "Субботник", "title_en": "Cleanup", "count": 2})
        self.assertEqual(data["club"]["reports"], 4)
        self.assertIsNone(data["top_percent"])  # в маленьком клубе место не показываем

    def test_january_shows_last_year(self):
        self.report(self.anna)
        with mock.patch("stats.services.timezone.localdate", return_value=date(2027, 1, 5)):
            data = self.get(self.anna, self.url).json()
        self.assertEqual((data["year"], data["points"]), (2026, 5))

    def test_place_only_for_upper_half(self):
        people = [self.person(f"p{i}", self.sport) for i in range(10)]
        for i, person in enumerate(people):
            self.report(person, points_awarded=i + 1)
        self.assertEqual(self.get(people[9], self.url).json()["top_percent"], 10)
        self.assertIsNone(self.get(people[0], self.url).json()["top_percent"])

    def test_soulmate_has_close_points_and_shared_teams(self):
        design = Command.objects.create(title="Дизайн")
        twin, same_points, same_team = (self.person("twin", self.sport), self.person("points", self.media),
                                        self.person("team", self.sport))
        design.volunteers.add(self.anna, twin)
        for person, points in ((self.anna, 20), (twin, 19), (same_points, 20), (same_team, 3), (self.president, 20)):
            self.report(person, points_awarded=points)
        self.assertEqual(self.get(self.anna, self.url).json()["soulmate"],
                         {"name": "Twin", "photo": "", "points": 19, "shared": ["Спорт", "Дизайн"]})

    def test_no_soulmate_when_nobody_is_alike(self):
        self.report(self.anna, points_awarded=20)
        self.assertIsNone(self.get(self.anna, self.url).json()["soulmate"])
        self.report(self.person("far", self.media), points_awarded=2)
        self.assertIsNone(self.get(self.anna, self.url).json()["soulmate"])
        self.assertIsNone(self.get(self.bek, self.url).json()["soulmate"])  # своих баллов ещё нет

    def test_persona_depends_on_the_year(self):
        def persona():
            return self.get(self.anna, self.url).json()["persona"]
        self.report(self.anna, date(2026, 1, 9))
        self.assertEqual(persona(), "heart")
        for month in range(2, 6):
            self.report(self.anna, date(2026, month, 9))
        self.assertEqual(persona(), "guru")
        for month in range(6, 9):
            self.report(self.anna, date(2026, month, 9))
        self.assertEqual(persona(), "evergreen")
        for _ in range(22):
            self.report(self.anna)
        self.assertEqual(persona(), "engine")

    def test_newcomer_without_reports(self):
        data = self.get(self.anna, self.url).json()
        self.assertEqual((data["points"], data["reports"], data["favourite"], data["persona"], data["best_month"]),
                         (0, 0, None, None, None))
