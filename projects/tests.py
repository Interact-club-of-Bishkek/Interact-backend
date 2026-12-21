from unittest import mock

from django.test import TestCase
from rest_framework.test import APIClient

from users.models import Volunteer


class ProjectCreatePermissionsTests(TestCase):
    url = "/api/projects/create/"

    def test_anonymous_cannot_create_project(self):
        resp = APIClient().post(self.url, {"name": "Спам"})
        self.assertIn(resp.status_code, (401, 403))

    def test_regular_volunteer_cannot_create_project(self):
        client = APIClient()
        client.force_authenticate(Volunteer.objects.create_user(login="vol", password="x12345678"))
        self.assertEqual(client.post(self.url, {"name": "Спам"}).status_code, 403)

    def test_wrong_bot_token_rejected(self):
        with mock.patch.dict("os.environ", {"BOT_API_TOKEN": "right"}):
            resp = APIClient().post(self.url, {"name": "Спам"}, HTTP_X_BOT_TOKEN="wrong")
        self.assertIn(resp.status_code, (401, 403))

    def test_bot_token_passes_permission_check(self):
        with mock.patch.dict("os.environ", {"BOT_API_TOKEN": "right"}):
            resp = APIClient().post(self.url, {"name": "Неполный проект"}, HTTP_X_BOT_TOKEN="right")
        # Доступ есть, дальше срабатывает обычная валидация полей
        self.assertEqual(resp.status_code, 400)


class PublicPagesTests(TestCase):
    def test_public_api_lists(self):
        client = APIClient()
        for url in ("/api/team-members/", "/api/faqs/", "/api/partners/", "/api/hero-slides/",
                    "/api/projects/recent/", "/api/projects/archive/", "/api/year-results/"):
            with self.subTest(url=url):
                self.assertNotIn(client.get(url).status_code, (401, 403, 500))
