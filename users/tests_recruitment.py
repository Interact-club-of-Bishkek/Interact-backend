import io
import json
from datetime import timedelta

from django.core.files.storage import default_storage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.utils import timezone
from PIL import Image
from rest_framework.test import APIClient

from users.models import (
    Recruitment, RecruitmentApplication, RecruitmentAttachment, RecruitmentQuestion, Volunteer,
)

URL = "/api/recruitments/applications/"


def photo(fmt="JPEG", size=(60, 40), name="IMG_1.JPG", mode="RGB", color="red", **save):
    out = io.BytesIO()
    Image.new(mode, size, color).save(out, fmt, **save)
    return SimpleUploadedFile(name, out.getvalue())


class RecruitmentCase(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.recruitment = Recruitment.objects.create(title="Весна 2027")
        # Номера вопросов нарочно идут не в порядке анкеты
        self.project = self.ask("Любимый проект", "select", 3, required=False, options=['Проект "Мейкин"'])
        self.parent = self.ask("Телефон родителей", "short_text", 4, required=False)
        self.name = self.ask("Имя и фамилия", "short_text", 1)
        self.phone = self.ask("Номер телефона", "short_text", 2)
        self.photo = self.ask("Ваше фото", "photo", 5)

    def ask(self, label, field_type, order, **kwargs):
        return RecruitmentQuestion.objects.create(
            recruitment=self.recruitment, label=label, field_type=field_type, order=order, **kwargs)

    def answers(self, **extra):
        return {f"q_{self.project.id}": 'Проект "Мейкин"', f"q_{self.parent.id}": "0555000000",
                f"q_{self.name.id}": "Асан Усенов", f"q_{self.phone.id}": "0700112233", **extra}

    def send(self, upload=None, answers=None, **extra):
        data = {"recruitment_slug": self.recruitment.slug, "answers": json.dumps(answers or self.answers()), **extra}
        if upload:
            data[f"file_q_{self.photo.id}"] = upload
        return self.client.post(URL, data, format="multipart")

    def assertRefused(self, response, text):
        self.assertEqual(response.status_code, 400)
        self.assertIn(text, response.data["error"])
        self.assertFalse(RecruitmentApplication.objects.exists())

    def login(self, role):
        user = Volunteer.objects.create_user(login=role, password="x12345678", role=role)
        self.client.force_authenticate(user)
        return user


class SubmitTests(RecruitmentCase):
    def saved(self):
        with default_storage.open(RecruitmentAttachment.objects.get().file.name) as f:
            image = Image.open(f)
            image.load()
        return image

    def test_photo_formats_become_jpeg(self):
        for fmt, name in (("JPEG", "a.JPEG"), ("PNG", "a.png"), ("HEIF", "IMG_2.HEIC"), ("WEBP", "a.webp"), ("JPEG", "image")):
            with self.subTest(name=name):
                RecruitmentApplication.objects.all().delete()
                self.assertEqual(self.send(photo(fmt, name=name)).status_code, 201)
                attachment = RecruitmentAttachment.objects.get()
                self.assertTrue(attachment.file.name.endswith(".jpg"))
                self.assertEqual(attachment.label, "Ваше фото")
                self.assertEqual(self.saved().format, "JPEG")

    def test_photo_is_upright_small_and_without_metadata(self):
        exif = Image.Exif()
        exif[274] = 6  # телефон держали вертикально
        exif[271] = "Phone"
        self.assertEqual(self.send(photo(size=(4000, 3000), exif=exif)).status_code, 201)
        image = self.saved()
        self.assertEqual(image.size, (1500, 2000))
        self.assertFalse(dict(image.getexif()))

    def test_transparent_png_gets_white_background(self):
        self.send(photo("PNG", name="a.png", mode="RGBA", color=(0, 0, 0, 0)))
        self.assertEqual(self.saved().getpixel((5, 5)), (255, 255, 255))

    def test_old_page_field_name_still_works(self):
        response = self.send(**{f"TEXT__q_{self.photo.id}": photo()})
        self.assertEqual(response.status_code, 201)

    def test_not_a_photo_is_refused(self):
        self.assertRefused(self.send(SimpleUploadedFile("a.jpg", b"<script>alert(1)</script>")), "Ваше фото")

    def test_required_photo_and_answer(self):
        self.assertRefused(self.send(), "Ваше фото")
        self.assertRefused(self.send(photo(), self.answers(**{f"q_{self.name.id}": "  "})), "Имя и фамилия")

    def test_optional_photo_can_be_skipped(self):
        RecruitmentQuestion.objects.filter(pk=self.photo.pk).update(required=False)
        self.assertEqual(self.send().status_code, 201)

    def test_video_must_be_a_video(self):
        video = self.ask("Видео", "video", 6, required=False)
        key = f"file_q_{video.id}"
        self.assertRefused(self.send(photo(), **{key: SimpleUploadedFile("a.html", b"x")}), "Видео")
        self.assertEqual(self.send(photo(), **{key: SimpleUploadedFile("a.MOV", b"x")}).status_code, 201)

    def test_closed_or_unknown_recruitment(self):
        self.assertRefused(self.send(photo(), recruitment_slug="nope"), "закрыт")
        Recruitment.objects.update(end_date=timezone.now() - timedelta(minutes=1))
        self.assertRefused(self.send(photo()), "закрыт")
        self.assertRefused(self.send(photo(), recruitment_slug=""), "закрыт")

    def test_broken_answers(self):
        for raw in ('["x"]', "{", '"x"', '{"q_1": {"a": 1}}'):
            with self.subTest(raw=raw):
                response = self.client.post(URL, {"answers": raw}, format="multipart")
                self.assertRefused(response, "Некорректный формат")


class ManageTests(RecruitmentCase):
    def setUp(self):
        super().setUp()
        self.assertEqual(self.send(photo()).status_code, 201)
        self.app = RecruitmentApplication.objects.get()

    def test_volunteer_cannot_change_application(self):
        self.login("volunteer")
        for path in ("/api/applications/", URL):
            url = f"{path}{self.app.id}/status/"
            self.assertEqual(self.client.patch(url, {"status": "accepted"}, format="json").status_code, 403)
            self.assertEqual(self.client.put(url, {"status": "accepted", "answers": {}}, format="json").status_code, 403)
        self.app.refresh_from_db()
        self.assertEqual(self.app.status, "pending")

    def test_president_moves_application(self):
        self.login("president")
        url = f"/api/applications/{self.app.id}/status/"
        for new in ("accepted", "stage_3"):
            self.assertEqual(self.client.patch(url, {"status": new}, format="json").data["status"], new)
        self.assertEqual(self.client.patch(url, {"status": "x"}, format="json").status_code, 400)

    def test_list_names_order_and_labels(self):
        RecruitmentAttachment.objects.update(label=f"q_{self.photo.id}")  # так сохраняли раньше
        self.login("president")
        row = self.client.get(URL).data[0]
        self.assertEqual(row["applicant_name"], "Асан Усенов")
        self.assertEqual(list(row["formatted_answers"]),
                         ["Имя и фамилия", "Номер телефона", "Любимый проект", "Телефон родителей"])
        self.assertEqual(row["files"][0]["label"], "Ваше фото")

    def test_old_broken_application_does_not_break_the_list(self):
        user = self.login("president")
        for answers in (["x"], {}):
            RecruitmentApplication.objects.create(recruitment=self.recruitment, answers=answers, volunteer=user)
        self.assertEqual(len(self.client.get(URL).data), 3)

    def test_list_does_not_slow_down_with_more_applications(self):
        self.login("president")
        for _ in range(5):
            RecruitmentApplication.objects.create(recruitment=self.recruitment, answers=self.answers())
        with self.assertNumQueries(4):  # заявки, файлы, наборы, вопросы
            self.client.get(URL)

    def test_pdf_lists(self):
        self.login("president")
        RecruitmentApplication.objects.create(
            recruitment=self.recruitment, answers=self.answers(**{f"q_{self.name.id}": "<b>Жук & Ко"}))
        for new, names in (("accepted", ["schedule-pdf"]), ("stage_3", ["stage3-table", "stage3-list"])):
            RecruitmentApplication.objects.update(status=new)
            for name in names:
                with self.subTest(name=name):
                    url = f"/api/applications/download-{name}/"
                    response = self.client.get(url, {"slug": self.recruitment.slug})
                    self.assertTrue(b"".join(response.streaming_content).startswith(b"%PDF"))
                    self.assertEqual(self.client.get(url, {"slug": "other"}).status_code, 404)

    def test_phone_is_the_volunteers_own(self):
        from users.recruitment import name_and_phone
        self.assertEqual(name_and_phone(self.app), ("Асан Усенов", "0700112233"))


class AdminPageTests(RecruitmentCase):
    def setUp(self):
        super().setUp()
        self.link = self.ask("Инстаграм", "short_text", 6, required=False)
        self.send(photo(), self.answers(**{
            f"q_{self.link.id}": "https://instagram.com/asan", f"q_{self.name.id}": "<script>alert(1)</script>"}))
        self.app = RecruitmentApplication.objects.get()
        admin = Volunteer.objects.create_superuser(login="root", password="x12345678")
        self.client.force_login(admin)

    def test_application_page_and_list(self):
        page = self.client.get(f"/admin/users/recruitmentapplication/{self.app.id}/change/").content.decode()
        self.assertNotIn("<script>alert(1)", page)
        self.assertNotIn('<img src="https://instagram.com', page)
        self.assertIn(f'<img src="{self.app.files.get().file.url}"', page)
        RecruitmentApplication.objects.update(status="stage_3")
        self.assertContains(self.client.get("/admin/users/recruitmentapplication/"), "3 этап")

    def test_script_link_in_answer_is_plain_text(self):
        RecruitmentApplication.objects.update(answers={f"q_{self.link.id}": "javascript:alert(1)///media/a.jpg"})
        page = self.client.get(f"/admin/users/recruitmentapplication/{self.app.id}/change/")
        self.assertNotContains(page, 'href="javascript:alert')

    def test_dates_are_shown_in_bishkek_time(self):
        start = timezone.make_aware(timezone.datetime(2027, 3, 1, 9, 0))
        Recruitment.objects.update(start_date=start)
        self.assertContains(self.client.get("/admin/users/recruitment/"), "01.03.27 09:00")

    def test_custom_admin_shows_the_applicant(self):
        page = self.client.get("/custom-admin/")
        self.assertContains(page, "0700112233")
        self.assertContains(page, "Весна 2027")
