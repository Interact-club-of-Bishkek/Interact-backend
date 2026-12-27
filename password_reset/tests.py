from unittest import mock

from django.core import mail
from django.core.cache import cache
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from password_reset.models import PasswordResetCode
from users.models import Volunteer


def code_from_mail():
    return mail.outbox[-1].subject.rsplit(" ", 1)[-1]


@override_settings(EMAIL_HOST="smtp.test", EMAIL_HOST_USER="club@test", EMAIL_HOST_PASSWORD="secret")
class PasswordResetTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.user = Volunteer.objects.create_user(login="aidana", password="old-pass-123")
        Volunteer.objects.filter(pk=self.user.pk).update(email="aidana@example.com", visible_password="old-pass-123")

    def request_code(self, identifier="aidana@example.com"):
        return self.client.post("/api/password-reset/request/", {"identifier": identifier}, format="json")

    def confirm(self, code, password="Nov1y-Parol!", identifier="aidana@example.com"):
        return self.client.post("/api/password-reset/confirm/",
                                {"identifier": identifier, "code": code, "new_password": password}, format="json")

    def test_full_flow_by_email(self):
        self.assertEqual(self.request_code().status_code, 200)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["aidana@example.com"])
        code = code_from_mail()
        self.assertEqual(len(code), 6)
        resp = self.confirm(code)
        self.assertEqual(resp.status_code, 200, resp.data)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("Nov1y-Parol!"))
        self.assertEqual(self.user.visible_password, "")
        # код одноразовый
        self.assertEqual(self.confirm(code, password="Drugoy-Parol-2").status_code, 400)

    def test_html_letter(self):
        Volunteer.objects.filter(pk=self.user.pk).update(name="<b>Аида</b>")
        self.request_code()
        message = mail.outbox[0]
        code = code_from_mail()
        html, mimetype = message.alternatives[0]
        self.assertEqual(mimetype, "text/html")
        for text in (message.body, html):
            self.assertIn(code, text)
            self.assertIn("aidana", text)
            self.assertIn("15 минут", text)
        # имя вводит сам волонтёр: разметка из него не должна попасть в письмо
        self.assertNotIn("<b>Аида", html)
        # логотип лежит в самом письме, и ссылка на него совпадает с вложением
        parts = {part.get_content_type(): part for part in message.message().walk()}
        self.assertIn("multipart/related", parts)
        self.assertIn(f"cid:{parts['image/png']['Content-ID'].strip('<>')}", html)

    def test_by_login(self):
        self.request_code("AIDANA")
        self.assertEqual(self.confirm(code_from_mail(), identifier="aidana").status_code, 200)

    def test_answer_shows_masked_address(self):
        detail = self.request_code("aidana").data["detail"]
        self.assertIn("a***@example.com", detail)
        self.assertNotIn("aidana@", detail)

    def test_unknown_account_is_reported(self):
        for identifier in ("nobody@example.com", "nobody", "", None):
            resp = self.request_code(identifier)
            self.assertEqual(resp.status_code, 400)
            self.assertIn("не найден", resp.data["error"])
        self.assertEqual(len(mail.outbox), 0)

    def test_match_ignores_case_and_stray_spaces(self):
        for identifier in (" AIDANA ", "Aidana@Example.com ", "aidana @example.com", "aidana@example.com\u200b"):
            PasswordResetCode.objects.all().delete()
            cache.clear()
            self.assertEqual(self.request_code(identifier).status_code, 200, repr(identifier))

    def test_not_found_suggests_domain_typo(self):
        self.assertIn("@icloud.com?", self.request_code("aidana@icloud.con").data["error"])

    def test_account_without_email_is_reported(self):
        for empty in ("", None):
            Volunteer.objects.filter(pk=self.user.pk).update(email=empty)
            resp = self.request_code("aidana")
            self.assertEqual(resp.status_code, 400)
            self.assertIn("не указана почта", resp.data["error"])
        self.assertEqual(len(mail.outbox), 0)

    def test_wrong_code_attempts_limited(self):
        self.request_code()
        code = code_from_mail()
        wrong = "000000" if code != "000000" else "111111"
        for _ in range(5):
            self.assertEqual(self.confirm(wrong).status_code, 400)
        # после 5 ошибок даже верный код не подходит
        self.assertEqual(self.confirm(code).status_code, 400)

    def test_weak_password_rejected(self):
        self.request_code()
        self.assertEqual(self.confirm(code_from_mail(), password="123").status_code, 400)

    def test_inactive_user_gets_no_mail(self):
        Volunteer.objects.filter(pk=self.user.pk).update(is_active=False)
        self.request_code()
        self.assertEqual(len(mail.outbox), 0)

    def test_new_code_invalidates_old_and_hourly_limit(self):
        self.request_code()
        first = code_from_mail()
        self.request_code()
        second = code_from_mail()
        self.request_code()
        resp = self.request_code()  # 4-й за час — письма не будет, и сайт об этом говорит
        self.assertEqual(resp.status_code, 429)
        self.assertIn("через час", resp.data["error"])
        self.assertEqual(len(mail.outbox), 3)
        if first != second:
            self.assertEqual(self.confirm(first).status_code, 400)
        self.assertEqual(PasswordResetCode.objects.filter(volunteer=self.user).count(), 3)

    def test_failed_send_is_reported_and_costs_nothing(self):
        self.request_code()
        first = code_from_mail()
        with mock.patch("password_reset.services.EmailMultiAlternatives.send", side_effect=OSError("smtp down")):
            for _ in range(4):
                self.assertEqual(self.request_code().status_code, 502)
        # неотправленные письма не тратят лимит, а код из дошедшего письма ещё действует
        self.assertEqual(PasswordResetCode.objects.filter(volunteer=self.user).count(), 1)
        self.assertEqual(self.confirm(first).status_code, 200)


class PasswordResetDisabledTests(TestCase):
    @override_settings(EMAIL_HOST="")
    def test_disabled_without_smtp(self):
        resp = APIClient().post("/api/password-reset/request/", {"identifier": "x"}, format="json")
        self.assertEqual(resp.status_code, 400)
        self.assertIn("не настроен", resp.data["error"])

    @override_settings(EMAIL_HOST="smtp.gmail.com", EMAIL_HOST_USER="", EMAIL_HOST_PASSWORD="")
    def test_disabled_without_mailbox_password(self):
        resp = APIClient().post("/api/password-reset/request/", {"identifier": "x"}, format="json")
        self.assertEqual(resp.status_code, 400)
        self.assertIn("не настроен", resp.data["error"])
