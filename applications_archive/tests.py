from django.test import TestCase
from rest_framework.test import APIClient

from commands.models import Application, Command
from users.models import Recruitment, RecruitmentApplication, Volunteer

from .models import ArchivedCommandApplication


def make_user(login, role="volunteer"):
    user = Volunteer.objects.create_user(login=login, password="x12345678")
    Volunteer.objects.filter(pk=user.pk).update(role=role)
    user.refresh_from_db()
    return user


class ArchiveMixin:
    list_url = archive_base = None

    def setUp(self):
        self.client = APIClient()
        self.president = make_user("pres", role="president")
        self.client.force_authenticate(self.president)

    def archive(self, app, value=True):
        return self.client.patch(f"{self.archive_base}{app.id}/archive/", {"is_archived": value}, format="json")

    def ids(self, query=""):
        resp = self.client.get(self.list_url + query)
        self.assertEqual(resp.status_code, 200)
        return [row["id"] for row in resp.data]

    def test_archive_and_restore_keeps_status(self):
        self.assertEqual(self.archive(self.app).status_code, 200)
        self.assertEqual(self.archive(self.app).status_code, 200)  # повторный клик не ломает
        self.assertEqual(self.ids(), [self.other.id])
        self.assertEqual(self.ids("?archived=true"), [self.app.id])
        self.assertTrue(self.client.get(self.list_url + "?archived=true").data[0]["is_archived"])

        self.assertEqual(self.archive(self.app, False).status_code, 200)
        self.assertCountEqual(self.ids(), [self.app.id, self.other.id])
        self.assertEqual(self.ids("?archived=true"), [])
        self.app.refresh_from_db()
        self.assertEqual(self.app.status, "accepted")

    def test_bad_value(self):
        for value in ("false", None, 1):
            self.assertEqual(self.archive(self.app, value).status_code, 400)
        self.assertEqual(len(self.ids()), 2)

    def bulk(self, ids, value=True):
        return self.client.post(self.archive_base + "archive/", {"ids": ids, "is_archived": value}, format="json")

    def test_bulk_archive_and_restore(self):
        both = [self.app.id, self.other.id]
        self.archive(self.app)  # уже в архиве, повтор не мешает остальным
        self.assertEqual(self.bulk(both).status_code, 200)
        self.assertEqual(self.ids(), [])
        self.assertCountEqual(self.ids("?archived=true"), both)
        self.assertEqual(self.bulk([self.app.id], False).status_code, 200)
        self.assertEqual(self.ids(), [self.app.id])
        self.app.refresh_from_db()
        self.assertEqual(self.app.status, "accepted")

    def test_bulk_bad_request(self):
        for ids in (None, [], "1", ["1"], [True]):
            self.assertEqual(self.bulk(ids).status_code, 400)
        self.assertEqual(self.bulk([self.app.id], "true").status_code, 400)
        self.assertEqual(len(self.ids()), 2)

    def test_bulk_only_management(self):
        self.client.force_authenticate(make_user("cur2", role="curator"))
        self.assertEqual(self.bulk([self.app.id]).status_code, 403)

    def test_only_management(self):
        for user in (make_user("vol"), make_user("cur", role="curator")):
            self.client.force_authenticate(user)
            self.assertEqual(self.archive(self.app).status_code, 403)
        self.client.force_authenticate(None)
        self.assertEqual(self.archive(self.app).status_code, 401)


class CommandArchiveTests(ArchiveMixin, TestCase):
    list_url = archive_base = "/commands-applications/"

    def setUp(self):
        super().setUp()
        self.leader = make_user("leader", role="curator")
        self.member = make_user("member")
        self.command = Command.objects.create(title="Эко", slug="eco", leader=self.leader)
        self.app = Application.objects.create(
            command=self.command, volunteer=self.member, answers={}, status="accepted")
        self.other = Application.objects.create(command=self.command, answers={})

    def test_leader_cannot_archive_and_does_not_see_archived(self):
        self.client.force_authenticate(self.leader)
        self.assertEqual(self.archive(self.app).status_code, 403)
        self.client.force_authenticate(self.president)
        self.archive(self.app)
        self.client.force_authenticate(self.leader)
        self.assertEqual(self.ids(), [self.other.id])

    def test_member_stays_in_command(self):
        self.archive(self.app)
        self.assertIn(self.member, self.command.volunteers.all())
        self.assertEqual(ArchivedCommandApplication.objects.get().archived_by, self.president)


class RecruitmentArchiveTests(ArchiveMixin, TestCase):
    list_url = "/api/recruitments/applications/"
    archive_base = "/api/applications/"

    def setUp(self):
        super().setUp()
        self.recruitment = Recruitment.objects.create(title="Осень", slug="autumn")
        self.app = RecruitmentApplication.objects.create(
            recruitment=self.recruitment, answers={}, status="accepted")
        self.other = RecruitmentApplication.objects.create(recruitment=self.recruitment, answers={})

    def test_archive_respects_recruitment_filter(self):
        self.archive(self.app)
        self.assertEqual(self.ids("?archived=true&slug=autumn"), [self.app.id])
        self.assertEqual(self.ids("?archived=true&slug=other"), [])

    def test_archived_not_in_admin_panel_queue(self):
        self.archive(self.other)
        boss = Volunteer.objects.create_superuser(login="boss", password="x12345678")
        self.client.force_login(boss)
        resp = self.client.get("/custom-admin/")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(list(resp.context["pending_apps"]), [])
