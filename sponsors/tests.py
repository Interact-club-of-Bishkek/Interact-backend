from datetime import datetime, time, timedelta
from importlib import import_module
from io import BytesIO
from types import SimpleNamespace
from unittest import mock

from django.apps import apps
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.utils import timezone
from openpyxl import load_workbook
from PIL import Image
from rest_framework.test import APIClient

from cash.models import CashEntry
from commands.models import Command
from directions.models import VolunteerDirection
from logs.audit import audit_request
from notifications.models import Notification
from projects.models import Project
from sponsors.models import MiniTeamPlan, ProjectOwner, SponsorCheckin
from sponsors.reminders import send_due_reminders
from users.models import ActivitySubmission, ActivityTask, AppSettings, MiniTeam, MiniTeamMembership, SponsorTask, Volunteer

API = "/api/miniteams/"


def picture():
    file = BytesIO()
    Image.new("RGB", (4, 4)).save(file, "PNG")
    return SimpleUploadedFile("cover.png", file.getvalue(), content_type="image/png")


class SponsorBaseTestCase(TestCase):
    def setUp(self):
        self.president = self.person("president", role="president")
        self.curator = self.person("curator", role="curator")
        self.other_curator = self.person("other", role="curator")
        self.sport = VolunteerDirection.objects.create(name="Спорт", responsible=self.curator)
        self.media = VolunteerDirection.objects.create(name="Медиа", responsible=self.other_curator)
        self.leader = self.person("leader", self.sport)
        self.basist = self.person("basist", self.sport)
        self.anna = self.person("anna", self.sport)
        self.bek = self.person("bek", self.media)
        self.today = timezone.localdate()

    def person(self, login, direction=None, **extra):
        user = Volunteer.objects.create_user(login=login, password="x12345678", name=login.title(), **extra)
        if direction:
            user.direction.add(direction)
        return user

    def api(self, user, method, path, body=None, status=200, **kwargs):
        client = APIClient()
        client.force_authenticate(user)
        kwargs.setdefault("format", "json")
        response = getattr(client, method)(API + path, body, **kwargs)
        self.assertEqual(response.status_code, status, getattr(response, "data", None))
        return response

    def at(self, day):
        """Перенести «сегодня» на другой день."""
        return mock.patch("django.utils.timezone.now", return_value=timezone.now() + (day - self.today))

    def new_team(self, **extra):
        """Мини-команда, как её создаёт куратор, с базистом и волонтёром."""
        body = {"title": "Обзвон", "parent": f"direction:{self.sport.pk}", "leader": self.leader.pk,
                "project_name": "Турнир по футболу", **extra}
        team = MiniTeam.objects.get(pk=self.api(self.curator, "post", "teams/", body, 201).data["id"])
        for person, role in ((self.basist, "basist"), (self.anna, "member")):
            self.api(self.leader, "post", f"teams/{team.pk}/members/", {"volunteer": person.pk, "roles": [role]})
        return team

    def new_sponsor(self, team, volunteer=None, name="Кофейня", **extra):
        self.api(self.basist, "post", f"teams/{team.pk}/sponsors/",
                 {"sponsor_name": name, "contact_info": "+996 555 000 000",
                  "assigned_volunteer": volunteer and volunteer.pk, **extra}, 201)
        return SponsorTask.objects.latest("pk")

    def team_data(self, user, team):
        return next(t for t in self.api(user, "get", "teams/").data["teams"] if t["id"] == team.pk)


class TeamTests(SponsorBaseTestCase):
    def test_curator_creates_team_with_draft_project(self):
        team = self.new_team()
        self.assertEqual(team.direction, self.sport)
        self.assertEqual(MiniTeamMembership.objects.get(volunteer=self.leader).role, "mini_curator")
        self.assertFalse(team.plan.project.is_published)
        self.assertEqual(team.plan.project.slug, "turnir-po-futbolu")
        self.assertTrue(Notification.objects.filter(volunteer=self.leader, title__contains="Обзвон").exists())

    def test_only_curators_create_and_only_in_their_direction(self):
        body = {"title": "x", "project_name": "y", "leader": self.bek.pk, "parent": f"direction:{self.media.pk}"}
        self.api(self.anna, "post", "teams/", body, 403)
        self.api(self.curator, "post", "teams/", body, 400)
        self.api(self.curator, "post", "teams/", {**body, "parent": f"direction:{self.sport.pk}"}, 400)  # чужой волонтёр
        self.api(self.president, "post", "teams/", body, 201)
        self.assertEqual(APIClient().get(API + "teams/").status_code, 401)

    def test_team_of_a_command(self):
        captain = self.person("captain")
        command = Command.objects.create(title="PR", leader=captain)
        command.volunteers.add(self.anna)
        body = {"title": "x", "project_name": "y", "leader": self.anna.pk, "parent": f"command:{command.pk}"}
        self.assertEqual(self.api(captain, "post", "teams/", body, 201).data["parent"]["name"], "PR")

    def test_mini_curator_picks_people_only_from_the_direction(self):
        team = self.new_team()
        zoe = self.person("zoe", self.sport)
        found = self.api(self.leader, "get", f"teams/{team.pk}/candidates/").data
        self.assertEqual([p["id"] for p in found], [zoe.pk])
        self.api(self.leader, "post", f"teams/{team.pk}/members/", {"volunteer": self.bek.pk}, 400)
        self.api(self.anna, "post", f"teams/{team.pk}/members/", {"volunteer": zoe.pk}, 403)

    def test_mini_curator_cannot_change_mini_curators_or_project(self):
        team = self.new_team()
        self.api(self.leader, "post", f"teams/{team.pk}/members/",
                 {"volunteer": self.anna.pk, "roles": ["mini_curator"]}, 403)
        self.api(self.leader, "post", f"teams/{team.pk}/remove-member/", {"volunteer": self.leader.pk}, 403)
        self.api(self.leader, "patch", f"teams/{team.pk}/", {"title": "Другое"}, 403)
        self.api(self.leader, "delete", f"teams/{team.pk}/", status=403)
        self.api(self.other_curator, "delete", f"teams/{team.pk}/", status=404)
        self.api(self.curator, "delete", f"teams/{team.pk}/", status=204)
        self.assertEqual(Project.objects.count(), 1)  # черновик проекта остаётся

    def test_several_positions(self):
        team = self.new_team()
        path = f"teams/{team.pk}/members/"
        self.api(self.leader, "post", path, {"volunteer": self.basist.pk, "roles": ["member", "basist"]})
        members = {m["name"]: m["roles"] for m in self.team_data(self.curator, team)["members"]}
        self.assertEqual(members, {"Leader": ["mini_curator"], "Basist": ["basist", "member"], "Anna": ["member"]})
        # Заполняет базу как базист и отмечается как обзвонщик
        sponsor = self.new_sponsor(team, self.basist)
        self.api(self.basist, "post", f"sponsors/{sponsor.pk}/check/", {"status": "review"})
        rows = self.team_data(self.curator, team)["report"]["volunteers"]
        self.assertEqual({r["name"]: r["review"] for r in rows}, {"Basist": 1, "Anna": 0})
        # Главная должность не важна: права даёт любая
        self.api(self.curator, "post", path, {"volunteer": self.anna.pk, "roles": ["mini_curator", "basist"]})
        self.api(self.anna, "patch", f"teams/{team.pk}/", {"deadline": "18:00"})
        self.assertEqual(Notification.objects.filter(volunteer=self.anna, title__startswith="Дедлайн").count(), 1)
        # Должность снимается вместе с правами
        self.api(self.leader, "post", path, {"volunteer": self.basist.pk, "roles": ["member"]})
        self.api(self.basist, "post", f"teams/{team.pk}/sponsors/", {"sponsor_name": "x", "contact_info": "@x"}, 403)
        self.api(self.leader, "post", path, {"volunteer": self.basist.pk, "roles": []}, 400)
        self.api(self.leader, "post", path, {"volunteer": self.basist.pk, "roles": ["boss"]}, 400)

    def test_mini_curator_takes_other_positions_but_keeps_the_main_one(self):
        team = self.new_team()
        path = f"teams/{team.pk}/members/"
        self.api(self.leader, "post", path, {"volunteer": self.leader.pk, "roles": ["mini_curator", "member"]})
        self.api(self.leader, "post", path, {"volunteer": self.leader.pk, "roles": ["member"]}, 403)
        self.api(self.curator, "post", path, {"volunteer": self.leader.pk, "roles": ["member"]})
        self.api(self.leader, "patch", f"teams/{team.pk}/", {"deadline": "18:00"}, 403)

    def test_profile_shows_all_positions(self):
        team = self.new_team()
        self.api(self.leader, "post", f"teams/{team.pk}/members/",
                 {"volunteer": self.basist.pk, "roles": ["member", "basist"]})
        client = APIClient()
        client.force_authenticate(self.basist)
        self.assertIn("(Волонтер (обзвонщик), Базист)", client.get("/api/profile/").data["role_display"])

    def test_removed_member_releases_open_sponsors(self):
        team = self.new_team()
        active, agreed = self.new_sponsor(team, self.anna), self.new_sponsor(team, self.anna, "Банк")
        self.api(self.anna, "post", f"sponsors/{agreed.pk}/check/", {"status": "agreed"})
        self.api(self.leader, "post", f"teams/{team.pk}/remove-member/", {"volunteer": self.anna.pk})
        active.refresh_from_db(), agreed.refresh_from_db()
        self.assertIsNone(active.assigned_volunteer)
        self.assertEqual(agreed.assigned_volunteer, self.anna)

    def test_deadline(self):
        team = self.new_team()
        path = f"teams/{team.pk}/"
        self.api(self.anna, "patch", path, {"deadline": "18:00"}, 403)
        self.api(self.leader, "patch", path, {"deadline": "07:00"}, 400)
        self.assertEqual(self.api(self.leader, "patch", path, {"deadline": "18:00"}).data["deadline"], "18:00")
        self.assertTrue(Notification.objects.filter(volunteer=self.anna, title__startswith="Дедлайн").exists())
        self.assertFalse(Notification.objects.filter(volunteer=self.leader, title__startswith="Дедлайн").exists())

    def test_curator_cannot_take_someone_elses_project(self):
        foreign = Project.objects.create(name="Чужой", is_published=False)
        team = self.new_team()
        self.api(self.curator, "patch", f"teams/{team.pk}/", {"project": foreign.pk}, 404)
        self.api(self.president, "patch", f"teams/{team.pk}/", {"project": foreign.pk})


class SponsorTableTests(SponsorBaseTestCase):
    def test_who_fills_the_table(self):
        team = self.new_team()
        body = {"sponsor_name": "x", "contact_info": "@x"}
        self.api(self.anna, "post", f"teams/{team.pk}/sponsors/", body, 403)
        self.api(self.bek, "post", f"teams/{team.pk}/sponsors/", body, 404)
        for user in (self.basist, self.leader, self.curator, self.president):
            self.api(user, "post", f"teams/{team.pk}/sponsors/", body, 201)

    def test_basist_role_fills_every_team(self):
        team = self.new_team()
        club_basist = self.person("clubbasist", role="basist")
        self.api(club_basist, "post", f"teams/{team.pk}/sponsors/", {"sponsor_name": "x", "contact_info": "@x"}, 201)
        self.api(club_basist, "patch", f"teams/{team.pk}/", {"deadline": self.today}, 403)
        self.assertFalse(self.api(club_basist, "get", "teams/").data["can_create"])

    def test_volunteer_marks_only_sponsors_given_to_them(self):
        team = self.new_team()
        zoe = self.person("zoe", self.sport)
        self.api(self.leader, "post", f"teams/{team.pk}/members/", {"volunteer": zoe.pk})
        own, free = self.new_sponsor(team, self.anna), self.new_sponsor(team)
        body = {"status": "review", "comment": "Перезвонить"}
        self.api(zoe, "post", f"sponsors/{own.pk}/check/", body, 403)
        self.api(self.anna, "post", f"sponsors/{own.pk}/check/", body)
        self.api(zoe, "post", f"sponsors/{free.pk}/check/", body, 403)
        self.api(self.basist, "patch", f"sponsors/{free.pk}/", {"assigned_volunteer": zoe.pk})
        self.api(zoe, "post", f"sponsors/{free.pk}/check/", body)
        free.refresh_from_db()
        self.assertEqual((free.assigned_volunteer, free.status, free.comment), (zoe, "review", "Перезвонить"))
        self.api(self.anna, "patch", f"sponsors/{own.pk}/", {"sponsor_name": "y"}, 403)
        self.api(self.anna, "delete", f"sponsors/{own.pk}/", status=403)

    def test_sponsor_goes_only_to_team_members(self):
        team = self.new_team()
        sponsor = self.new_sponsor(team)
        self.api(self.basist, "patch", f"sponsors/{sponsor.pk}/", {"assigned_volunteer": self.bek.pk}, 400)
        self.api(self.basist, "patch", f"sponsors/{sponsor.pk}/", {"assigned_volunteer": self.anna.pk})

    def test_second_mark_of_the_day_replaces_the_first(self):
        sponsor = self.new_sponsor(self.new_team(), self.anna)
        for status in ("pending", "review"):
            self.api(self.anna, "post", f"sponsors/{sponsor.pk}/check/", {"status": status})
        self.assertEqual(SponsorCheckin.objects.get().status, "review")
        self.api(self.anna, "post", f"sponsors/{sponsor.pk}/check/", {"status": "maybe"}, 400)
        self.assertEqual(len(self.api(self.anna, "get", f"sponsors/{sponsor.pk}/history/").data), 1)
        self.api(self.bek, "get", f"sponsors/{sponsor.pk}/history/", status=404)


class DailyMarksTests(SponsorBaseTestCase):
    def setUp(self):
        super().setUp()
        self.team = self.new_team(deadline="18:00")
        self.sponsor = self.new_sponsor(self.team, self.anna)

    def day(self, number):
        return self.at(self.today + timedelta(days=number))

    def mark(self, status):
        self.api(self.anna, "post", f"sponsors/{self.sponsor.pk}/check/", {"status": status})

    def anna_report(self):
        data = self.team_data(self.curator, self.team)
        return data["sponsors"][0]["needs_checkin"], data["report"]["volunteers"][0]["missed_days"]

    def test_mark_is_expected_every_day_until_verdict(self):
        self.assertEqual(self.anna_report(), (True, 0))
        self.mark("review")
        self.assertEqual(self.anna_report(), (False, 0))
        with self.day(1):
            self.assertEqual(self.anna_report(), (True, 0))
        with self.day(3):
            self.assertEqual(self.anna_report(), (True, 2))
            self.mark("agreed")
            self.assertEqual(self.anna_report(), (False, 2))
        with self.day(5):
            self.assertEqual(self.anna_report(), (False, 2))  # после согласия дни не считаются

    def test_marks_are_expected_until_verdict_without_end_date(self):
        with self.day(60):
            self.assertEqual(self.anna_report(), (True, 59))
            self.mark("rejected")
        with self.day(90):
            self.assertEqual(self.anna_report(), (False, 59))

    def test_reassigned_sponsor_does_not_bring_old_misses(self):
        with self.day(3):
            self.api(self.basist, "patch", f"sponsors/{self.sponsor.pk}/", {"assigned_volunteer": self.leader.pk})
        with self.day(4):
            report = self.team_data(self.curator, self.team)["report"]["volunteers"]
            self.assertEqual({r["name"]: r["missed_days"] for r in report}, {"Leader": 0, "Anna": 0})

    def test_no_deadline_means_no_daily_marks(self):
        self.api(self.leader, "patch", f"teams/{self.team.pk}/", {"deadline": None})
        with self.day(3):
            self.assertEqual(self.anna_report(), (False, 0))

    def test_new_time_keeps_misses_but_pause_starts_over(self):
        path = f"teams/{self.team.pk}/"
        with self.day(3):
            self.api(self.leader, "patch", path, {"deadline": "20:00"})
            self.assertEqual(self.anna_report(), (True, 2))
            self.api(self.leader, "patch", path, {"deadline": None})
        with self.day(6):
            self.api(self.leader, "patch", path, {"deadline": "20:00"})
            self.assertEqual(self.anna_report(), (True, 0))

    def test_teams_created_before_plans_still_work(self):
        MiniTeamPlan.objects.all().delete()
        self.sponsor.tracking.delete()
        self.assertEqual(self.anna_report(), (False, 0))
        self.api(self.leader, "patch", f"teams/{self.team.pk}/", {"deadline": "18:00"})
        self.assertEqual(self.anna_report(), (True, 0))


class PointsClaimTests(SponsorBaseTestCase):
    def setUp(self):
        super().setUp()
        self.monday = self.today + timedelta(days=7 - self.today.weekday())
        self.team = self.new_team()
        self.cafe = self.new_sponsor(self.team, self.anna)
        self.bank = self.new_sponsor(self.team, self.anna, "Банк")
        self.daily = ActivityTask.objects.create(title="Обновление", points=1)
        self.agreed = ActivityTask.objects.create(title="Согласие", points=5)
        self.choose(self.daily, self.agreed)

    def choose(self, daily, agreed, user=None, status=200):
        return self.api(user or self.leader, "patch", f"teams/{self.team.pk}/",
                        {"daily_task": daily and daily.pk, "agreed_task": agreed and agreed.pk}, status)

    def mark(self, sponsor, status, day=0, user=None, comment=""):
        with self.at(self.monday + timedelta(days=day)):
            return self.api(user or self.anna, "post", f"sponsors/{sponsor.pk}/check/",
                            {"status": status, "comment": comment}).data

    def review(self, user, claim, body):
        client = APIClient()
        client.force_authenticate(user)
        return client.patch(f"/api/curator/submissions/{claim.pk}/", body, format="json").status_code

    def test_marks_of_a_week_make_one_claim(self):
        self.mark(self.cafe, "review", 0, comment="Перезвонить")
        self.mark(self.bank, "rejected", 0)
        data = self.mark(self.cafe, "agreed", 1, comment="Дадут\nчай")
        claim = ActivitySubmission.objects.get(task=self.daily)
        self.assertEqual((claim.volunteer, claim.direction, claim.status, claim.quantity, claim.points_awarded),
                         (self.anna, self.sport, "pending", 3, 3))
        first, second = f"{self.monday:%d.%m}", f"{self.monday + timedelta(days=1):%d.%m}"
        self.assertEqual(claim.description.splitlines(), [
            f"• Кофейня (Обзвон): Согласие. Дадут чай. Отметки: {first}, {second}",
            f"• Банк (Обзвон): Отказ. Отметки: {first}"])
        self.assertIn(True, [s["claimed"] for s in data["sponsors"]])
        bonus = ActivitySubmission.objects.get(task=self.agreed)
        self.assertEqual((bonus.quantity, bonus.points_awarded), (1, 5))
        self.assertEqual(bonus.description, f"• Кофейня (Обзвон): Согласие. Дадут чай. Отметки: {second}")

    def test_second_mark_of_the_day_is_not_paid_twice(self):
        self.mark(self.cafe, "review")
        self.mark(self.cafe, "review")
        self.assertEqual(ActivitySubmission.objects.get().quantity, 1)
        self.mark(self.cafe, "pending")  # «Ожидает внимания»: звонка не было
        self.assertFalse(ActivitySubmission.objects.exists())

    def test_verdict_closes_the_sponsor_for_the_volunteer(self):
        for sponsor, verdict in ((self.cafe, "agreed"), (self.bank, "rejected")):
            self.mark(sponsor, verdict)
            self.assertFalse(next(s for s in self.team_data(self.anna, self.team)["sponsors"]
                                  if s["id"] == sponsor.pk)["can_check"])
            for day in (0, 1):
                with self.at(self.monday + timedelta(days=day)):
                    self.api(self.anna, "post", f"sponsors/{sponsor.pk}/check/", {"status": "review"}, 403)

    def test_corrected_verdict_changes_claims_and_consent_is_paid_once(self):
        self.mark(self.cafe, "agreed")
        self.mark(self.cafe, "review", user=self.basist)
        self.assertFalse(ActivitySubmission.objects.filter(task=self.agreed).exists())
        self.assertIn("На рассмотрении", ActivitySubmission.objects.get(task=self.daily).description)
        self.mark(self.cafe, "agreed", 1)
        self.mark(self.cafe, "review", 2, user=self.basist)
        self.mark(self.cafe, "agreed", 3)
        self.assertEqual(ActivitySubmission.objects.get(task=self.agreed).quantity, 1)
        # Базист сам себе обзвонщик: правка готового вердикта не считается новым обновлением
        self.api(self.basist, "patch", f"sponsors/{self.bank.pk}/", {"assigned_volunteer": self.basist.pk})
        for day in range(3):
            self.mark(self.bank, "agreed", day, user=self.basist)
        self.assertEqual({(s.task, s.quantity) for s in ActivitySubmission.objects.filter(volunteer=self.basist)},
                         {(self.daily, 1), (self.agreed, 1)})

    def test_mini_curator_chooses_tasks(self):
        other = Command.objects.create(title="Чужая", direction=self.media)
        foreign = ActivityTask.objects.create(title="Чужое", command=other)
        fine = ActivityTask.objects.create(title="⚠️ Штраф / Списание баллов", is_flexible=True)
        titles = [t["title"] for t in self.api(self.leader, "get", f"teams/{self.team.pk}/tasks/").data]
        self.assertEqual(sorted(titles), ["Обновление", "Согласие"])
        self.choose(foreign, None, status=400)
        self.choose(None, fine, status=400)
        self.choose(None, None, user=self.anna, status=403)
        self.choose(None, None, user=self.basist, status=403)
        self.api(self.anna, "get", f"teams/{self.team.pk}/tasks/", status=403)
        self.assertEqual(self.choose(self.agreed, None).data["daily_task"]["title"], "Согласие")

    def test_no_claims_without_chosen_tasks(self):
        self.choose(None, None)
        self.mark(self.cafe, "agreed")
        self.assertFalse(ActivitySubmission.objects.exists())

    def test_new_claim_after_review_and_next_week(self):
        self.mark(self.cafe, "review", 0)
        claim = ActivitySubmission.objects.get()
        self.assertEqual(self.review(self.curator, claim, {"status": "approved"}), 200)
        self.anna.refresh_from_db()
        self.assertEqual(self.anna.point, 1)
        self.mark(self.cafe, "review", 0)  # тот же день уже оплачен
        self.assertEqual(ActivitySubmission.objects.count(), 1)
        self.mark(self.bank, "review", 1)
        self.mark(self.bank, "review", 7)
        self.assertEqual(ActivitySubmission.objects.filter(status="pending", quantity=1).count(), 2)

    def test_only_responsible_volunteer_gets_points(self):
        self.mark(self.cafe, "review", user=self.basist)
        self.assertFalse(ActivitySubmission.objects.exists())

    def test_no_claim_while_submission_is_closed(self):
        AppSettings.objects.filter(pk=AppSettings.get_settings().pk).update(is_points_submission_open=False)
        self.mark(self.cafe, "review")
        self.mark(self.bank, "agreed")
        self.assertFalse(ActivitySubmission.objects.exists())
        self.assertEqual(SponsorCheckin.objects.count(), 2)
        self.assertFalse(self.api(self.anna, "get", "teams/").data["points_open"])

    def test_curator_does_not_approve_a_grown_claim_by_old_number(self):
        self.mark(self.cafe, "review")
        self.mark(self.bank, "review")
        claim = ActivitySubmission.objects.get()
        self.assertEqual(self.review(self.curator, claim, {"status": "approved", "points_awarded": 1,
                                                           "seen_quantity": 1}), 409)
        self.assertEqual(self.review(self.curator, claim, {"status": "approved", "points_awarded": 2,
                                                           "seen_quantity": 2}), 200)

    def test_command_claim_goes_to_its_leader(self):
        captain = self.person("captain")
        command = Command.objects.create(title="PR", leader=captain, direction=self.media)
        MiniTeam.objects.filter(pk=self.team.pk).update(command=command, direction=None)
        self.mark(self.cafe, "review")
        claim = ActivitySubmission.objects.get()
        self.assertEqual((claim.command, claim.direction), (command, self.media))
        self.assertEqual(self.review(captain, claim, {"status": "approved"}), 200)

    def test_number_in_the_task_title_is_how_many_marks_its_points_cost(self):
        self.choose(ActivityTask.objects.create(title="Обзвон более 3 спонсоров", points=1), None)
        points = []
        for day in range(5):
            self.mark(self.cafe, "review", day)
            points.append(str(ActivitySubmission.objects.get().points_awarded))
        self.assertEqual(points, ["0.3", "0.7", "1.0", "1.3", "1.7"])
        self.assertEqual(self.review(self.curator, ActivitySubmission.objects.get(), {"status": "approved"}), 200)
        self.anna.refresh_from_db()
        self.assertEqual(str(self.anna.point), "1.7")

    def test_report_written_by_hand_stays_separate(self):
        manual = ActivitySubmission.objects.create(volunteer=self.anna, task=self.daily, direction=self.sport,
                                                   date=self.monday, description="Сама звонила")
        self.mark(self.cafe, "review")
        self.mark(self.bank, "review")
        self.assertEqual(ActivitySubmission.objects.exclude(pk=manual.pk).get().quantity, 2)
        manual.refresh_from_db()
        self.assertEqual((manual.description, manual.quantity), ("Сама звонила", 1))


class ReminderTests(SponsorBaseTestCase):
    """Дедлайн каждый день в 18:00."""

    def setUp(self):
        super().setUp()
        with self.clock(0, 10):
            self.team = self.new_team(deadline="18:00")
            self.cafe = self.new_sponsor(self.team, self.anna, "Кофейня")
            self.new_sponsor(self.team, name="Без волонтёра")
        Notification.objects.all().delete()

    def clock(self, day, hour, minute=0):
        moment = timezone.make_aware(datetime.combine(self.today + timedelta(days=day), time(hour, minute)))
        return mock.patch("django.utils.timezone.now", return_value=moment)

    def remind(self, day, hour, minute=0):
        """Кто и что получил в этот момент."""
        Notification.objects.all().delete()
        with self.clock(day, hour, minute):
            send_due_reminders()
        return [(n.volunteer, n.title, n.text) for n in Notification.objects.all()]

    def mark(self, status, day):
        with self.clock(day, 12):
            self.api(self.anna, "post", f"sponsors/{self.cafe.pk}/check/", {"status": status})

    def test_daily_reminder_comes_once_an_hour_before(self):
        self.assertEqual(self.remind(0, 16, 59), [])
        self.assertEqual(self.remind(0, 17), [(self.anna, "Отметьтесь до 18:00: Обзвон", "Сегодня нет отметки: Кофейня")])
        self.assertEqual(self.remind(0, 17, 1), [])
        self.assertEqual(len(self.remind(1, 17, 30)), 1)

    def test_no_reminder_after_the_time_has_passed(self):
        self.assertEqual(self.remind(0, 18), [])

    def test_marked_sponsor_is_reminded_only_next_day(self):
        self.mark("review", 1)
        self.assertEqual(self.remind(1, 17), [])
        self.assertEqual(len(self.remind(2, 17)), 1)

    def test_reminders_stop_after_verdict(self):
        for verdict in ("agreed", "rejected"):
            SponsorTask.objects.update(status="review")
            self.assertEqual(len(self.remind(30, 17)), 1)
            MiniTeamPlan.objects.update(reminded_on=None)
            self.mark(verdict, 31)
            self.assertEqual(self.remind(32, 17), [])
            MiniTeamPlan.objects.update(reminded_on=None)

    def test_moved_deadline_reminds_again(self):
        self.assertEqual(len(self.remind(0, 17)), 1)
        with self.clock(0, 17, 10):
            self.api(self.leader, "patch", f"teams/{self.team.pk}/", {"deadline": "21:00"})
        self.assertEqual(self.remind(0, 17, 11), [])
        self.assertEqual(len(self.remind(0, 20)), 1)

    def test_deadline_set_within_the_hour_does_not_send_twice(self):
        with self.clock(0, 17, 10):
            self.api(self.leader, "patch", f"teams/{self.team.pk}/", {"deadline": "18:05"})
        self.assertEqual(self.remind(0, 17, 11), [])


class ProjectDraftTests(SponsorBaseTestCase):
    def setUp(self):
        super().setUp()
        self.team = self.new_team()
        self.project = self.team.plan.project
        self.path = f"projects/{self.project.pk}/"

    def fill(self, user=None):
        start = timezone.now() + timedelta(days=9)
        return self.api(user or self.curator, "patch", self.path, {
            "title": "Описание", "category": "sport", "phone_number": "+996", "address": "Бишкек", "image": picture(),
            "time_start": start.isoformat(), "time_end": (start + timedelta(hours=2)).isoformat()}, format="multipart")

    def on_site(self):
        return ("Турнир по футболу" in self.client.get("/projects/").content.decode(),
                self.client.get("/projects/turnir-po-futbolu/").status_code,
                len(self.client.get("/api/projects/recent/").json()),
                "turnir-po-futbolu" in self.client.get("/sitemap.xml").content.decode(),
                sum(len(d["projects"]) for d in self.client.get("/api/project-directions/").json()))

    def test_draft_is_hidden_until_published(self):
        self.fill()
        self.assertEqual(self.on_site(), (False, 404, 0, False, 0))
        self.assertFalse(Notification.objects.filter(title__startswith="Новый проект").exists())
        self.api(self.curator, "post", self.path + "publish/")
        self.assertEqual(self.on_site()[:4], (True, 200, 1, True))
        told = Notification.objects.filter(title__startswith="Новый проект", volunteer=self.anna)
        self.assertEqual(told.count(), 1)
        self.api(self.curator, "patch", self.path, {"address": "Ош"})
        self.assertEqual(told.count(), 1)

    def test_incomplete_draft_is_not_published(self):
        response = self.api(self.curator, "post", self.path + "publish/", status=400)
        self.assertIn("обложка", str(response.data))

    def test_published_project_cannot_be_emptied(self):
        self.fill()
        self.api(self.curator, "post", self.path + "publish/")
        self.api(self.curator, "patch", self.path, {"address": ""}, 400)

    def test_who_edits_projects(self):
        for user in (self.other_curator, self.leader, self.basist):
            self.api(user, "patch", self.path, {"name": "x"}, 404)
            self.assertEqual(self.api(user, "get", "projects/").data["projects"], [])
        self.fill(self.president)
        self.assertEqual(self.api(self.curator, "get", "projects/").data["projects"][0]["missing"], [])

    def test_curator_deletes_project_but_team_stays(self):
        sponsor = self.new_sponsor(self.team, self.anna)
        for user in (self.other_curator, self.leader, self.basist, self.anna):
            self.api(user, "delete", self.path, status=404)
        self.api(self.curator, "delete", self.path, status=204)
        self.assertFalse(Project.objects.exists())
        self.assertTrue(SponsorTask.objects.filter(pk=sponsor.pk).exists())
        self.assertIsNone(self.team_data(self.curator, self.team)["project"])

    def test_project_stays_with_curator_after_team_is_deleted(self):
        self.api(self.curator, "delete", f"teams/{self.team.pk}/", status=204)
        shown = self.api(self.curator, "get", "projects/").data["projects"]
        self.assertEqual([p["id"] for p in shown], [self.project.pk])
        self.assertEqual(self.api(self.other_curator, "get", "projects/").data["projects"], [])
        self.api(self.curator, "patch", self.path, {"address": "Ош"})
        again = self.new_team(title="Снова", project_name="", project=self.project.pk)
        self.assertEqual(again.plan.project, self.project)
        self.api(self.curator, "delete", f"teams/{again.pk}/", status=204)
        self.api(self.curator, "delete", self.path, status=204)

    def test_lost_projects_are_returned_from_the_log(self):
        restore = import_module("sponsors.migrations.0006_fill_project_owners").fill
        lead = self.person("lead", role="teamlead")
        command = Command.objects.create(title="PR (#7)", leader=lead)
        second = MiniTeam.objects.create(title="PR-обзвон", command=command)
        fair = Project.objects.create(name="Ярмарка", is_published=False)
        MiniTeamPlan.objects.create(miniteam=second, project=fair)
        with audit_request(SimpleNamespace(user=self.president, path="/api/")):
            self.team.delete()
            second.delete()
        kept = MiniTeam.objects.create(title="Живая", direction=self.media)
        live = Project.objects.create(name="Фест", is_published=False)
        MiniTeamPlan.objects.create(miniteam=kept, project=live)
        ProjectOwner.objects.all().delete()
        restore(apps, None)
        restore(apps, None)
        self.assertEqual(set(ProjectOwner.objects.values_list("project", "direction", "command")),
                         {(self.project.pk, self.sport.pk, None), (fair.pk, None, command.pk),
                          (live.pk, self.media.pk, None)})
        self.assertEqual(ProjectOwner.objects.count(), 3)

    def test_team_lead_deletes_own_project_and_team(self):
        lead = self.person("lead", role="teamlead")
        command = Command.objects.create(title="PR", leader=lead)
        team = MiniTeam.objects.create(title="PR-обзвон", command=command)
        project = Project.objects.create(name="Ярмарка", is_published=False)
        MiniTeamPlan.objects.create(miniteam=team, project=project)
        self.api(lead, "delete", self.path, status=404)
        self.api(lead, "delete", f"teams/{self.team.pk}/", status=404)
        self.api(lead, "delete", f"projects/{project.pk}/", status=204)
        self.api(lead, "delete", f"teams/{team.pk}/", status=204)

    def test_shared_project_is_deleted_by_president_only(self):
        other = MiniTeam.objects.create(title="Медиа", direction=self.media)
        MiniTeamPlan.objects.create(miniteam=other, project=self.project)
        self.api(self.curator, "delete", self.path, status=403)
        self.api(self.president, "delete", self.path, status=204)
        self.api(self.president, "delete", f"teams/{other.pk}/", status=204)

    def test_project_with_money_is_not_deleted(self):
        CashEntry.objects.create(project=self.project, kind="income", amount=100, title="Спонсор")
        for user in (self.curator, self.president):
            response = self.api(user, "delete", self.path, status=400)
            self.assertIn("касс", str(response.data))
        self.assertTrue(Project.objects.filter(pk=self.project.pk).exists())

    def test_same_names_get_different_addresses(self):
        self.assertEqual(Project.objects.create(name="Турнир по футболу", is_published=False).slug,
                         "turnir-po-futbolu-2")


class ExcelTests(SponsorBaseTestCase):
    def book(self, user):
        return load_workbook(BytesIO(self.api(user, "get", "teams/excel/").content))

    def test_one_sheet_per_direction_with_tables_in_a_column(self):
        first = self.new_team(deadline="18:00")
        self.new_team(title="Соцсети")
        sponsor = self.new_sponsor(first, self.anna, "=1+1")
        self.api(self.anna, "post", f"sponsors/{sponsor.pk}/check/", {"status": "agreed", "comment": "Дадут воду"})
        self.api(self.president, "post", "teams/", {"title": "Медиа-обзвон", "leader": self.bek.pk,
                 "parent": f"direction:{self.media.pk}", "project_name": "Фест"}, 201)

        book = self.book(self.president)
        self.assertEqual(book.sheetnames, ["Отчёт", "Медиа", "Спорт"])
        sheet = book["Спорт"]
        rows = [[cell.value for cell in row] for row in sheet.iter_rows()]
        self.assertEqual((rows[0][0], rows[3][0]), ("Спорт", "Мини-команда: Обзвон"))
        self.assertIn("Проект: Турнир по футболу    Мини-куратор: Leader    Дедлайн: каждый день в 18:00", rows[4][0])
        self.assertEqual(rows[6][:4], ["Спонсор", "Номер / инста / ссылка", "Вердикт", "Комментарий"])
        self.assertEqual(rows[7][:5], ["=1+1", "+996 555 000 000", "Согласие", "Дадут воду", "Anna"])
        self.assertEqual(rows[7][5].date(), self.today)
        self.assertEqual(sheet.cell(8, 1).data_type, "s")  # не формула
        self.assertEqual(sheet.cell(8, 2).hyperlink.target, "tel:+996555000000")
        self.assertEqual(sheet.cell(8, 3).fill.fgColor.rgb, "00C6EFCE")
        self.assertEqual((rows[8][0], rows[9][0]), (None, None))
        self.assertIn("Соцсети", rows[10][0])
        report = [[cell.value for cell in row] for row in book["Отчёт"].iter_rows()]
        self.assertEqual(report[-1], ["Итого", None, None, None, 1, 1, 0, 0, 0, 0, 1])

        self.assertEqual(self.book(self.curator).sheetnames, ["Отчёт", "Спорт"])
        self.api(self.anna, "get", "teams/excel/", status=403)

    def test_who_downloads_what(self):
        own = self.new_team()
        near = MiniTeam.objects.create(title="Соседняя", direction=self.sport)
        squad = Command.objects.create(title="Забег", direction=self.sport)
        inner = MiniTeam.objects.create(title="Команда направления", command=squad)
        far = MiniTeam.objects.create(title="Чужая", direction=self.media)
        club_basist = self.person("clubbasist", self.media, role="basist")
        everything = {own, near, inner, far}
        sport = everything - {far}
        for user, scope, expected in ((self.president, "all", everything), (self.curator, "direction", sport),
                                      (self.basist, "direction", sport), (club_basist, "direction", {far}),
                                      (self.leader, "team", {own}), (self.anna, None, set())):
            with self.subTest(user=user.login):
                data = self.api(user, "get", "teams/").data
                self.assertEqual(data["export"], scope)
                shown = {t["id"] for t in data["teams"]}
                self.assertEqual({t["id"] for t in data["teams"] if t["rights"]["export"]},
                                 {t.pk for t in expected} & shown)
                if scope:
                    titles = {row[1].value for row in self.book(user)["Отчёт"].iter_rows(min_row=5)} - {None}
                    self.assertEqual(titles, {t.title for t in expected})
                for team in everything:
                    self.api(user, "get", f"teams/excel/?team={team.pk}", status=200 if team in expected else 403)
        self.api(self.president, "get", "teams/excel/?team=x", status=403)

    def test_one_team_file_has_only_this_team(self):
        team = self.new_team()
        self.new_team(title="Соцсети")
        content = self.api(self.curator, "get", f"teams/excel/?team={team.pk}").content
        self.assertEqual([row[1].value for row in load_workbook(BytesIO(content))["Отчёт"].iter_rows(min_row=5)],
                         ["Обзвон", None])

    def test_sheet_names_are_valid_and_unique(self):
        long = "Очень длинное направление клуба: спорт/здоровье "
        for number in (1, 2):
            direction = VolunteerDirection.objects.create(name=f"{long}{number}")
            MiniTeam.objects.create(title="x", direction=direction)
        names = self.book(self.president).sheetnames
        self.assertEqual(len(set(names)), 3)
        self.assertTrue(all(len(name) <= 31 for name in names))
