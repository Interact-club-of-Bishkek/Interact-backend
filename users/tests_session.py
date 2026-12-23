from datetime import timedelta

from django.test import TestCase
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from users.models import Volunteer


class SessionTests(TestCase):
    """Вход в кабинет не слетает через сутки, но заканчивается при смене пароля."""

    def setUp(self):
        self.volunteer = Volunteer.objects.create_user(login="vol", password="x12345678")
        self.tokens = APIClient().post("/api/login/", {"login": "vol", "password": "x12345678"}).json()

    def profile(self, access):
        return APIClient().get("/api/profile/", HTTP_AUTHORIZATION=f"Bearer {access}").status_code

    def refresh(self, token):
        return APIClient().post("/api/token/refresh/", {"refresh": token})

    def test_expired_access_can_be_renewed(self):
        expired = AccessToken(self.tokens["access"])
        expired.set_exp(lifetime=-timedelta(minutes=1))
        self.assertEqual(self.profile(expired), 401)
        renewed = self.refresh(self.tokens["refresh"]).json()
        self.assertEqual(self.profile(renewed["access"]), 200)
        self.assertEqual(self.refresh(renewed["refresh"]).status_code, 200)

    def test_lost_renewal_response_does_not_log_out(self):
        self.refresh(self.tokens["refresh"])  # ответ не дошёл до телефона
        self.assertEqual(self.refresh(self.tokens["refresh"]).status_code, 200)

    def test_password_change_ends_all_sessions(self):
        self.volunteer.set_password("new12345678")
        self.volunteer.save()
        self.assertEqual(self.profile(self.tokens["access"]), 401)
        renewed = self.refresh(self.tokens["refresh"])
        if renewed.status_code == 200:
            self.assertEqual(self.profile(renewed.json()["access"]), 401)

    def test_disabled_account_is_locked_out(self):
        self.volunteer.is_active = False
        self.volunteer.save()
        self.assertEqual(self.profile(self.tokens["access"]), 401)
