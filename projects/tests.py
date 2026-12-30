import base64
import json
import re
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from projects.models import FAQ, HeroSlide, Project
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


class HeroSlideTests(TestCase):
    PIXEL = base64.b64decode("R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7")

    def test_photo_is_enough(self):
        self.client.force_login(Volunteer.objects.create_superuser(login="boss", password="x12345678"))
        photo = SimpleUploadedFile("banner.gif", self.PIXEL, content_type="image/gif")
        resp = self.client.post("/admin/projects/heroslide/add/", {"image": photo, "is_active": "on", "order": 0})
        self.assertRedirects(resp, "/admin/projects/heroslide/")
        self.assertContains(self.client.get("/admin/projects/heroslide/"), f"Фото №{HeroSlide.objects.get().pk}")
        slide = APIClient().get("/api/hero-slides/").json()[0]
        self.assertTrue(slide["image"])
        self.assertEqual({slide[key] for key in ("title", "badge", "description", "button_text", "button_url")}, {""})


class PublicPagesTests(TestCase):
    def test_public_api_lists(self):
        client = APIClient()
        for url in ("/api/team-members/", "/api/faqs/", "/api/partners/", "/api/hero-slides/",
                    "/api/projects/recent/", "/api/projects/archive/", "/api/year-results/"):
            with self.subTest(url=url):
                self.assertNotIn(client.get(url).status_code, (401, 403, 500))


class SearchEngineTests(TestCase):
    """То, по чему Google и Яндекс находят сайт."""

    def make_project(self, **kwargs):
        now = timezone.now()
        defaults = dict(name="Турнир", title="Описание турнира", slug="turnir", image="project/x.png",
                        category="sport", phone_number="1", address="Бишкек", time_start=now, time_end=now)
        return Project.objects.create(**{**defaults, **kwargs})

    def test_sitemap_uses_real_domain_and_lists_past_projects(self):
        self.make_project(is_archived=True)
        body = self.client.get("/sitemap.xml").content.decode()
        self.assertNotIn("example.com", body)
        self.assertIn("<loc>https://interact-club.kg/volunteer/</loc>", body)
        self.assertIn("<loc>https://interact-club.kg/projects/turnir/</loc>", body)

    def test_robots_points_to_sitemap_and_keeps_api_open(self):
        body = self.client.get("/robots.txt").content.decode()
        self.assertIn("Sitemap: https://interact-club.kg/sitemap.xml", body)
        self.assertIn("Disallow: /admin/", body)
        self.assertNotIn("Disallow: /api", body)

    def test_public_pages_have_one_canonical_on_main_domain(self):
        self.make_project()
        for url in ("/", "/about/", "/donate/", "/volunteer/", "/sponsorship/", "/projects/", "/photos/",
                    "/projects/turnir/", "/privacy-policy/", "/terms-of-use/"):
            with self.subTest(url=url):
                body = self.client.get(url, HTTP_HOST="volunteer.interact-club.kg").content.decode()
                self.assertEqual(body.count('rel="canonical"'), 1)
                self.assertIn(f'<link rel="canonical" href="https://interact-club.kg{url}">', body)
                self.assertEqual(body.count("<h1"), 1)

    def test_faq_is_in_page_html(self):
        FAQ.objects.create(question="Как стать волонтёром?", answer="Заполнить анкету")
        for url in ("/", "/volunteer/"):
            with self.subTest(url=url):
                self.assertContains(self.client.get(url), "Как стать волонтёром?")

    def test_service_addresses_ask_not_to_be_indexed(self):
        for url in ("/api/faqs/", "/api/profile/", "/commands/", "/login/", "/book/", "/join-commands/",
                    "/president-panel/"):
            with self.subTest(url=url):
                self.assertIn("noindex", self.client.get(url).headers.get("X-Robots-Tag", ""))

    def test_public_pages_stay_indexable(self):
        self.make_project()
        for url in ("/", "/about/", "/donate/", "/volunteer/", "/sponsorship/", "/projects/", "/projects/turnir/",
                    "/privacy-policy/", "/terms-of-use/", "/game/", "/promotion/"):
            with self.subTest(url=url):
                resp = self.client.get(url)
                self.assertEqual(resp.status_code, 200)
                self.assertNotIn("X-Robots-Tag", resp.headers)
                self.assertNotContains(resp, "noindex")
                self.assertContains(resp, f'<link rel="canonical" href="https://interact-club.kg{url}">', count=1)

    def test_emails_are_hidden_from_cloudflare_rewriting(self):
        """Иначе Cloudflare подменяет почту ссылкой /cdn-cgi/l/email-protection, а она отвечает 404."""
        for url in ("/", "/sponsorship/", "/privacy-policy/", "/terms-of-use/", "/promotion/"):
            with self.subTest(url=url):
                html = self.client.get(url).content.decode()
                html = re.sub(r"(?s)<!--email_off-->.*?<!--/email_off-->|<script.*?</script>", "", html)
                self.assertNotRegex(html, r"[\w.]+@[\w-]+\.[a-z]{2,}")

    def test_volunteer_page_leads_to_the_game(self):
        self.assertContains(self.client.get("/volunteer/"), 'href="/game/"')
        self.assertContains(self.client.get("/game/"), "js/game-1/main.js")

    def test_unknown_project_returns_404(self):
        self.assertEqual(self.client.get("/projects/net-takogo/").status_code, 404)

    def test_catalog_links_only_to_upcoming_projects(self):
        future = timezone.now() + timezone.timedelta(days=3)
        self.make_project(slug="budushchiy", time_start=future, time_end=future)
        self.make_project(slug="proshlyy")
        self.make_project(slug="chernovik", is_published=False)
        resp = self.client.get("/projects/")
        self.assertContains(resp, '<a href="/projects/budushchiy/">')
        self.assertNotContains(resp, "proshlyy")
        self.assertNotContains(resp, "chernovik")

    def test_project_page_has_event_markup(self):
        self.make_project(title="Описание </script><b>x</b>", price=450)
        body = self.client.get("/projects/turnir/").content.decode()
        raw = body.split('<script type="application/ld+json">')[1].split("</script>")[0]
        data = json.loads(raw)
        self.assertEqual((data["@type"], data["name"], data["offers"]["price"]), ("Event", "Турнир", 450))
        self.assertTrue(data["image"].startswith("https://interact-club.kg/"))
        # Поля, о которых напоминает Google Search Console
        self.assertEqual(data["eventStatus"], "https://schema.org/EventScheduled")
        self.assertTrue(data["performer"]["name"])
        self.assertEqual(data["offers"]["availability"], "https://schema.org/SoldOut")
        self.assertLessEqual(data["offers"]["validFrom"], data["startDate"])

    def test_upcoming_project_is_open_for_booking(self):
        future = timezone.now() + timezone.timedelta(days=3)
        self.make_project(time_start=future, time_end=future)
        self.assertContains(self.client.get("/projects/turnir/"), "https://schema.org/InStock")


class SharedHeaderFooterTests(TestCase):
    """Шапка и футер на публичных страницах одинаковые (кроме подсветки активного пункта меню)."""

    PAGES = ["/", "/about/", "/projects/", "/projects/net-takogo/", "/sponsorship/", "/volunteer/",
             "/donate/", "/privacy-policy/", "/terms-of-use/"]

    def _block(self, html, tag):
        found = re.search(rf"<{tag}\b.*?</{tag}>", html, re.S)
        self.assertIsNotNone(found, tag)
        return found.group(0)

    def test_header_and_footer_are_the_same_everywhere(self):
        pages = {url: self.client.get(url).content.decode() for url in self.PAGES}
        for url, html in pages.items():
            with self.subTest(url=url):
                self.assertEqual(html.count('id="navbar"'), 1)
                self.assertNotIn("{#", html)  # многострочный {# #} Django выводит на страницу как текст
                self.assertEqual(html.count('id="ridge"'), 1)
                self.assertEqual(self._block(html, "footer"), self._block(pages["/"], "footer"))
                self.assertEqual(self._links(html), self._links(pages["/"]))

    def _links(self, html):
        return re.findall(r'<a href="([^"]+)"', self._block(html, "header"))

    def test_active_menu_item_is_highlighted(self):
        for url in ["/about/", "/projects/", "/sponsorship/", "/volunteer/"]:
            with self.subTest(url=url):
                nav = self._block(self.client.get(url).content.decode(), "nav")
                self.assertEqual(re.findall(r'<a href="([^"]+)" class="[^"]*">[^<]*<span class="nav-underline', nav), [url])
