import re

from django.contrib.staticfiles import finders
from django.test import SimpleTestCase, TestCase


class PwaTests(SimpleTestCase):
    """Сайт можно установить на телефон как приложение."""

    def test_manifest_is_installable(self):
        resp = self.client.get("/manifest.webmanifest")
        self.assertEqual(resp["Content-Type"], "application/manifest+json")
        data = resp.json()
        self.assertEqual(data["display"], "standalone")
        self.assertEqual({icon["sizes"] for icon in data["icons"]}, {"192x192", "512x512"})
        for icon in data["icons"]:
            with self.subTest(icon=icon["src"]):
                self.assertIsNotNone(finders.find(icon["src"].removeprefix("/static/")))

    def test_service_worker_is_served_from_root_and_never_cached(self):
        resp = self.client.get("/sw.js")
        self.assertTrue(resp["Content-Type"].startswith("text/javascript"))
        self.assertIn("no-store", resp["Cache-Control"])
        self.assertNotIn("{%", resp.content.decode())

    def test_offline_page_needs_no_other_hosts(self):
        body = self.client.get("/offline/").content.decode()
        self.assertEqual(re.findall(r'(?:src|href)="https?://', body), [])


class PwaPagesTests(TestCase):
    def test_volunteer_and_curator_pages_offer_install(self):
        for url in ("/cabinet/", "/curator-panel/"):
            with self.subTest(url=url):
                body = self.client.get(url).content.decode()
                self.assertEqual(body.count('rel="manifest"'), 1)
                self.assertIn("data-pwa-install", body)

    def test_public_pages_do_not_mention_the_app(self):
        for url in ("/", "/about/", "/projects/", "/volunteer/", "/sponsorship/", "/donate/", "/game/",
                    "/join-commands/", "/login/", "/net-takoy-stranicy/"):
            with self.subTest(url=url):
                body = self.client.get(url).content.decode()
                self.assertNotIn('rel="manifest"', body)
                self.assertNotIn("pwa", body.lower())
