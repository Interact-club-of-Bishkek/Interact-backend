import re
from datetime import date
from unittest import mock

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

    def test_new_year_icons_in_december_and_january(self):
        files = ("icon-192.png", "icon-512.png", "icon-maskable-512.png", "apple-touch-icon.png")
        for day, folder in ((date(2026, 11, 30), "img/pwa"), (date(2026, 12, 1), "img/pwa/newyear"),
                            (date(2027, 1, 31), "img/pwa/newyear"), (date(2027, 2, 1), "img/pwa")):
            with self.subTest(day=day), mock.patch("interact.newyear.timezone.localdate", return_value=day):
                icons = self.client.get("/manifest.webmanifest").json()["icons"]
                self.assertEqual({icon["src"].rpartition("/")[0] for icon in icons}, {f"/static/{folder}"})
                for page in ("/sw.js", "/offline/"):
                    self.assertContains(self.client.get(page), f"/static/{folder}/icon-192.png")
                for name in files:
                    self.assertIsNotNone(finders.find(f"{folder}/{name}"))

    def test_service_worker_is_served_from_root_and_never_cached(self):
        resp = self.client.get("/sw.js")
        self.assertTrue(resp["Content-Type"].startswith("text/javascript"))
        self.assertIn("no-store", resp["Cache-Control"])
        self.assertNotIn("{%", resp.content.decode())

    def test_offline_page_needs_no_other_hosts(self):
        body = self.client.get("/offline/").content.decode()
        self.assertEqual(re.findall(r'(?:src|href)="https?://', body), [])


class SnowTests(TestCase):
    pages = ("/", "/about/", "/projects/", "/volunteer/", "/sponsorship/", "/donate/", "/privacy-policy/", "/terms-of-use/",
             "/join-commands/", "/login/", "/cabinet/", "/curator-panel/", "/president-panel/", "/net-takoy-stranicy/")

    def test_snow_only_in_december_and_january(self):
        for day, count in ((date(2026, 12, 23), 1), (date(2027, 1, 31), 1), (date(2027, 2, 1), 0)):
            with mock.patch("interact.newyear.timezone.localdate", return_value=day):
                for url in self.pages:
                    with self.subTest(day=day, url=url):
                        self.assertEqual(self.client.get(url).content.decode().count("js/snow.js"), count)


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
