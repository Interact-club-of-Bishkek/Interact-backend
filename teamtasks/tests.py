from datetime import datetime, time, timedelta
from unittest import mock

from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from notifications.models import Notification
from sponsors.tests import SponsorBaseTestCase
from teamtasks.models import TeamTask
from teamtasks.reminders import send_task_reminders
from users.models import MiniTeamMembership


class BoardTestCase(SponsorBaseTestCase):
    def setUp(self):
        super().setUp()
        self.team = self.new_team()
        Notification.objects.all().delete()

    def add(self, by=None, status=201, **extra):
        body = {"team": self.team.pk, "title": "Напечатать афиши", **extra}
        self.api(by or self.leader, "post", "board/", body, status)
        return TeamTask.objects.last()

    def tasks(self, user):
        return self.team_data(user, self.team)["tasks"]


class BoardTests(BoardTestCase):
    def test_leader_adds_task_and_assignee_is_told(self):
        due = self.today + timedelta(days=5)
        self.add(deadline=str(due), assignee=self.anna.pk, note="Формат А3")
        row = self.tasks(self.anna)[0]
        self.assertEqual((row["title"], row["status"], row["deadline"], row["assignee"]["id"], row["mine"], row["can_move"]),
                         ("Напечатать афиши", "todo", due, self.anna.pk, True, True))
        note = Notification.objects.get()
        self.assertEqual(note.volunteer, self.anna)
        self.assertIn(f"{due:%d.%m.%Y}", note.text)
        self.assertEqual(note.url, f"/cabinet/?tab=miniboard&board={self.team.pk}")

    def test_who_may_add(self):
        self.add(self.curator)
        self.add(self.president)
        self.add(self.anna, 403)
        self.add(self.basist, 403)
        self.add(self.bek, 404)
        self.add(self.other_curator, 404)
        self.assertEqual(TeamTask.objects.count(), 2)

    def test_bad_input(self):
        self.add(status=400, title=" ")
        self.add(status=400, deadline=str(self.today - timedelta(days=1)))
        self.add(status=400, assignee=self.bek.pk)
        self.add(status=404, team="abc")

    def test_overdue_task_can_still_be_edited(self):
        task = self.add(deadline=str(self.today))
        yesterday = self.today - timedelta(days=1)
        TeamTask.objects.update(deadline=yesterday)
        self.api(self.leader, "patch", f"board/{task.pk}/", {"title": "Афиши", "deadline": str(yesterday)})

    def test_member_moves_only_own_task_and_only_status(self):
        task = self.add(assignee=self.anna.pk)
        path = f"board/{task.pk}/"
        self.api(self.basist, "patch", path, {"status": "done"}, 403)
        self.api(self.anna, "patch", path, {"status": "done", "title": "x"}, 403)
        self.api(self.bek, "patch", path, {"status": "done"}, 404)
        self.api(self.anna, "patch", path, {"status": "bad"}, 400)
        self.api(self.anna, "patch", path, {"status": "done"})
        task.refresh_from_db()
        self.assertIsNotNone(task.done_at)
        self.api(self.anna, "patch", path, {"status": "doing"})
        task.refresh_from_db()
        self.assertIsNone(task.done_at)

    def test_free_task_is_taken_once(self):
        task = self.add()
        self.assertTrue(self.tasks(self.anna)[0]["can_take"])
        self.assertFalse(self.tasks(self.curator)[0]["can_take"])
        self.api(self.curator, "post", f"board/{task.pk}/take/", status=403)
        self.api(self.anna, "post", f"board/{task.pk}/take/")
        self.api(self.leader, "post", f"board/{task.pk}/take/", status=400)
        task.refresh_from_db()
        self.assertEqual((task.assignee, task.status), (self.anna, "doing"))

    def test_only_leaders_delete(self):
        task = self.add(assignee=self.anna.pk)
        self.api(self.anna, "delete", f"board/{task.pk}/", status=403)
        self.assertEqual(self.api(self.leader, "delete", f"board/{task.pk}/").data["tasks"], [])

    def test_removed_member_frees_unfinished_tasks(self):
        doing = self.add(assignee=self.anna.pk)
        done = self.add(assignee=self.anna.pk)
        self.api(self.anna, "patch", f"board/{doing.pk}/", {"status": "doing"})
        self.api(self.anna, "patch", f"board/{done.pk}/", {"status": "done"})
        self.api(self.leader, "post", f"teams/{self.team.pk}/remove-member/", {"volunteer": self.anna.pk})
        doing.refresh_from_db()
        done.refresh_from_db()
        self.assertEqual((doing.assignee, doing.status), (None, "todo"))
        self.assertEqual(done.assignee, self.anna)

    def test_team_with_tasks_is_deleted_whole(self):
        self.add(assignee=self.anna.pk)
        self.api(self.curator, "delete", f"teams/{self.team.pk}/", status=204)
        self.assertFalse(TeamTask.objects.exists() or MiniTeamMembership.objects.exists())

    def test_order_nearest_deadline_first(self):
        self.add(title="без срока")
        self.add(title="позже", deadline=str(self.today + timedelta(days=9)))
        self.add(title="скоро", deadline=str(self.today + timedelta(days=1)))
        self.assertEqual([t["title"] for t in self.tasks(self.anna)], ["скоро", "позже", "без срока"])

    def test_list_does_not_query_per_task(self):
        def count():
            with CaptureQueriesContext(connection) as queries:
                self.tasks(self.anna)
            return len(queries)
        self.add(assignee=self.anna.pk)
        count()  # первый запрос прогревает кеш
        one = count()
        for _ in range(5):
            self.add(assignee=self.basist.pk)
        self.assertEqual(count(), one)

    def test_notified_only_about_new_person_or_deadline(self):
        task = self.add(assignee=self.anna.pk)
        path = f"board/{task.pk}/"
        self.api(self.leader, "patch", path, {"title": "Афиши А3"})
        self.assertEqual(Notification.objects.count(), 1)
        self.api(self.leader, "patch", path, {"deadline": str(self.today + timedelta(days=3))})
        self.api(self.leader, "patch", path, {"assignee": self.leader.pk})  # себе не пишем
        self.assertEqual(Notification.objects.filter(volunteer=self.anna).count(), 2)
        self.assertEqual(Notification.objects.count(), 2)


class ReminderTests(BoardTestCase):
    def remind(self, days, hour):
        moment = timezone.make_aware(datetime.combine(self.today + timedelta(days=days), time(hour)))
        with mock.patch("django.utils.timezone.now", return_value=moment):
            return send_task_reminders()

    def test_once_the_day_before_from_ten(self):
        self.add(deadline=str(self.today + timedelta(days=3)), assignee=self.anna.pk)
        self.assertEqual([self.remind(1, 12), self.remind(2, 9), self.remind(2, 10), self.remind(2, 11), self.remind(3, 10)],
                         [0, 0, 1, 0, 0])
        self.assertEqual(Notification.objects.first().title, "Срок завтра: Напечатать афиши")

    def test_moved_deadline_reminds_again(self):
        task = self.add(deadline=str(self.today + timedelta(days=1)), assignee=self.anna.pk)
        self.assertEqual(self.remind(0, 10), 1)
        self.api(self.leader, "patch", f"board/{task.pk}/", {"deadline": str(self.today + timedelta(days=4))})
        self.assertEqual(self.remind(3, 10), 1)

    def test_silent_for_done_free_and_at_night(self):
        due = str(self.today + timedelta(days=1))
        self.add(deadline=due)
        done = self.add(deadline=due, assignee=self.anna.pk)
        self.assertEqual(self.remind(0, 22), 0)
        self.api(self.anna, "patch", f"board/{done.pk}/", {"status": "done"})
        self.assertEqual(self.remind(0, 12), 0)
