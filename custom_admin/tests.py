from django.contrib.admin.sites import site
from django.test import RequestFactory, TestCase

from commands.admin import ApplicationAdmin
from commands.models import Application, Command
from custom_admin.docs import ORDER
from directions.models import VolunteerDirection
from users.models import Volunteer


class AdminDocsTests(TestCase):
    def setUp(self):
        self.admin = Volunteer.objects.create_user(login="boss", password="x12345678")
        self.admin.role = "admin"
        self.admin.is_staff = True
        self.admin.save()
        self.curator = Volunteer.objects.create_user(login="cur", password="x12345678")
        self.curator.role = "curator"
        self.curator.is_staff = True
        self.curator.save()
        self.volunteer = Volunteer.objects.create_user(login="vol", password="x12345678")

    def test_anonymous_redirected_to_login(self):
        resp = self.client.get("/admin/docs/")
        self.assertEqual(resp.status_code, 302)
        self.assertIn("/admin/login/", resp["Location"])

    def test_volunteer_without_staff_redirected(self):
        self.client.force_login(self.volunteer)
        self.assertEqual(self.client.get("/admin/docs/").status_code, 302)

    def test_admin_sees_every_page(self):
        self.client.force_login(self.admin)
        for slug in ORDER:
            resp = self.client.get(f"/admin/docs/{slug}/")
            self.assertEqual(resp.status_code, 200, slug)
            self.assertNotContains(resp, "Раздел только для администраторов сервера")

    def test_curator_does_not_see_server_pages(self):
        self.client.force_login(self.curator)
        resp = self.client.get("/admin/docs/server/")
        self.assertContains(resp, "Раздел только для администраторов сервера")
        self.assertNotContains(resp, "147.45.107.186")
        resp = self.client.get("/admin/docs/volunteers/")
        self.assertContains(resp, "Как считаются баллы")
        self.assertNotContains(resp, 'href="/admin/docs/server/"')

    def test_unknown_page_404(self):
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get("/admin/docs/nope/").status_code, 404)

    def test_admin_index_links_to_docs(self):
        self.client.force_login(self.admin)
        self.assertContains(self.client.get("/admin/"), "/admin/docs/")


class LogsPageTests(TestCase):
    def test_logs_page_requires_staff(self):
        resp = self.client.get("/logs/")
        self.assertEqual(resp.status_code, 302)


class BulkAcceptApplicationsTests(TestCase):
    def test_bulk_accept_adds_volunteers_to_command(self):
        leader = Volunteer.objects.create_user(login="leader", password="x12345678")
        member = Volunteer.objects.create_user(login="member", password="x12345678")
        direction = VolunteerDirection.objects.create(name="Экология")
        command = Command.objects.create(title="Эко", slug="eco", leader=leader, direction=direction)
        app = Application.objects.create(command=command, volunteer=member, answers={})

        request = RequestFactory().post("/")
        ApplicationAdmin(Application, site).mark_accepted(request, Application.objects.filter(pk=app.pk))

        app.refresh_from_db()
        self.assertEqual(app.status, "accepted")
        self.assertIn(member, command.volunteers.all())
