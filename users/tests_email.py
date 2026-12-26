from django.test import TestCase
from rest_framework.test import APIClient

from users.models import Volunteer


class RegistrationEmailTests(TestCase):
    def register(self, **data):
        payload = {"login": "newbie", "password": "pass12345"}
        payload.update(data)
        return APIClient().post("/api/register/", payload, format="json")

    def test_email_required(self):
        resp = self.register()
        self.assertEqual(resp.status_code, 400)
        self.assertIn("email", resp.data)
        self.assertEqual(self.register(email="  ").status_code, 400)
        self.assertEqual(self.register(email="not-an-email").status_code, 400)
        self.assertFalse(Volunteer.objects.filter(login="newbie").exists())

    def test_email_saved_lowercase(self):
        self.assertEqual(self.register(email=" Aida@Example.COM ").status_code, 201)
        self.assertEqual(Volunteer.objects.get(login="newbie").email, "aida@example.com")

    def test_email_must_be_unique(self):
        other = Volunteer.objects.create_user(login="other", password="x12345678")
        Volunteer.objects.filter(pk=other.pk).update(email="aida@example.com")
        resp = self.register(email="AIDA@example.com")
        self.assertEqual(resp.status_code, 400)
        self.assertIn("email", resp.data)

    def test_domain_typo_is_rejected_with_hint(self):
        for typo, right in [("gmail.con", "gmail.com"), ("gmial.com", "gmail.com"), ("mail.ry", "mail.ru")]:
            resp = self.register(email=f"aida@{typo}")
            self.assertEqual(resp.status_code, 400, typo)
            self.assertIn(f"@{right}?", str(resp.data["email"][0]))
        self.assertEqual(self.register(email="aida@school.edu.kg").status_code, 201)


class ProfileEmailTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = Volunteer.objects.create_user(login="vol", password="x12345678")
        self.client.force_authenticate(self.user)

    def patch(self, **data):
        return self.client.patch("/api/profile/", data, format="multipart")

    def test_user_without_email_can_still_save_profile(self):
        self.assertEqual(self.patch(name="Имя", email="").status_code, 200)

    def test_add_email(self):
        self.assertEqual(self.patch(email="Vol@Example.com").status_code, 200)
        self.user.refresh_from_db()
        self.assertEqual(self.user.email, "vol@example.com")

    def test_cannot_remove_email(self):
        Volunteer.objects.filter(pk=self.user.pk).update(email="vol@example.com")
        self.user.refresh_from_db()
        self.assertEqual(self.patch(email="").status_code, 400)

    def test_cannot_take_someone_elses_email(self):
        other = Volunteer.objects.create_user(login="other", password="x12345678")
        Volunteer.objects.filter(pk=other.pk).update(email="taken@example.com")
        self.assertEqual(self.patch(email="Taken@example.com").status_code, 400)

    def test_keeping_own_email_is_fine(self):
        Volunteer.objects.filter(pk=self.user.pk).update(email="vol@example.com")
        self.user.refresh_from_db()
        self.assertEqual(self.patch(email="vol@example.com", name="X").status_code, 200)
