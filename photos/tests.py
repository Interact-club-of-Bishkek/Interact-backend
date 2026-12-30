from datetime import timedelta
from io import BytesIO

from django.core.files.storage import default_storage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.utils import timezone
from PIL import Image
from rest_framework.test import APIClient

from directions.models import VolunteerDirection
from logs.models import ActionLog
from notifications.models import Notification
from projects.models import HeroSlide, Project
from users.models import Volunteer

from . import views
from .models import ProjectPhoto


def picture(kind="JPEG", size=(1200, 900)):
    out = BytesIO()
    Image.new("RGB", size, "red").save(out, kind)
    return SimpleUploadedFile(f"IMG_1.{kind.lower()}", out.getvalue())


class PhotoTests(TestCase):
    url = "/api/photos/"

    def setUp(self):
        self.direction = VolunteerDirection.objects.create(name="Спорт")
        self.president = self.client_for("boss", role="president")
        self.vol = self.client_for("vol", direction=self.direction)
        now = timezone.now()
        self.project = Project.objects.create(name="Interact Cup", slug="cup", image="project/x.png", title="Турнир",
                                              category="sport", phone_number="1", address="Бишкек",
                                              time_start=now, time_end=now + timedelta(hours=1))
        self.draft = Project.objects.create(name="Черновик", is_published=False)
        Notification.objects.all().delete()  # о новом проекте

    def client_for(self, login, direction=None, **extra):
        client = APIClient()
        client.user = Volunteer.objects.create_user(login=login, password="x12345678", name=login, **extra)
        if direction:
            client.user.direction.add(direction)
        client.force_authenticate(client.user)
        return client

    def add(self, client=None, **extra):
        return (client or self.vol).post(self.url, {"project": self.project.pk, "image": picture(), **extra})

    def review(self, ids, approve=True, client=None):
        with self.captureOnCommitCallbacks(execute=True):
            return (client or self.president).post(f"{self.url}review/", {"ids": ids, "approve": approve}, format="json")

    def hero(self):
        return APIClient().get("/api/hero-slides/").json()

    def test_only_approved_photos_are_public(self):
        photo = self.add().json()
        self.assertFalse(photo["approved"])
        self.assertEqual(self.hero(), [])
        self.assertNotContains(self.client.get("/projects/cup/"), "data-album-photo")
        self.assertNotContains(self.client.get("/photos/"), "Interact Cup")

        self.assertEqual(self.review([photo["id"]]).json(), {"reviewed": 1})
        saved = ProjectPhoto.objects.get()
        slide, = self.hero()
        self.assertEqual(slide, {"image": f"http://testserver{saved.image.url}", "project_name": "Interact Cup",
                                 "project_url": "/projects/cup/#photos"})
        self.assertContains(self.client.get("/projects/cup/"), saved.thumb.url)
        self.assertContains(self.client.get("/photos/"), "1 фото")

        Project.objects.filter(pk=self.project.pk).update(is_published=False)
        self.assertEqual(self.hero(), [])
        self.assertNotContains(self.client.get("/photos/"), "Interact Cup")

    def test_who_may_send_and_review(self):
        photo = self.add().json()["id"]
        stranger = self.client_for("new")  # зарегистрировался, но в клуб не принят
        other = self.client_for("other", direction=self.direction)
        self.assertEqual(self.add(APIClient()).status_code, 401)
        self.assertEqual(self.add(stranger).status_code, 403)
        self.assertEqual(self.add(self.client_for("cur", role="curator")).status_code, 201)
        for client in (self.vol, other, stranger):
            self.assertEqual(self.review([photo], client=client).status_code, 403)
        self.assertEqual(other.get(self.url).json(), [])
        self.assertEqual(other.get(self.url, {"pending": 1}).json(), [])
        self.assertEqual(other.delete(f"{self.url}{photo}/").status_code, 404)
        self.assertEqual([p["id"] for p in self.vol.get(self.url).json()], [photo])
        self.assertEqual(len(self.president.get(self.url, {"pending": 1}).json()), 2)
        self.assertEqual(ProjectPhoto.objects.pending().count(), 2)

    def test_reject_and_delete_erase_files(self):
        rejected, own, approved = (self.add().json()["id"] for _ in range(3))
        self.review([approved])
        names = {p.pk: (p.image.name, p.thumb.name) for p in ProjectPhoto.objects.all()}
        self.review([rejected, approved], approve=False)  # одобренное отклонить уже нельзя, только удалить
        self.assertEqual(set(ProjectPhoto.objects.values_list("pk", flat=True)), {own, approved})
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(self.vol.delete(f"{self.url}{own}/").status_code, 204)
            self.project.delete()
        self.assertFalse(ProjectPhoto.objects.exists())
        for pair in names.values():
            for name in pair:
                self.assertFalse(default_storage.exists(name))

    def test_photo_becomes_jpeg_with_thumbnail(self):
        for kind in ("PNG", "HEIF"):
            self.assertEqual(self.add(image=picture(kind, (2600, 1300))).status_code, 201, kind)
            photo = ProjectPhoto.objects.first()
            for file, size in ((photo.image, (2000, 1000)), (photo.thumb, (640, 320))):
                image = Image.open(file)
                self.assertEqual((image.format, image.size), ("JPEG", size))
        self.assertEqual(self.add(image=SimpleUploadedFile("a.jpg", b"text")).status_code, 400)
        self.assertEqual(self.add(project=self.draft.pk).status_code, 400)

    def test_notifications_do_not_spam(self):
        ids = [self.add().json()["id"] for _ in range(3)]
        about = lambda client: Notification.objects.filter(volunteer=client.user).count()
        self.assertEqual(about(self.president), 1)
        self.review(ids[:2])
        self.assertEqual(about(self.vol), 0)
        self.review(ids[2:], approve=False)
        self.assertEqual(about(self.vol), 1)

    def test_president_photo_is_published_at_once(self):
        self.assertTrue(self.add(self.president).json()["approved"])
        self.assertEqual(self.president.get(self.url, {"project": self.project.pk}).json()[0]["author"], "boss")
        self.assertEqual(self.vol.get(f"{self.url}projects/").json(),
                         [{"id": self.project.pk, "name": "Interact Cup", "count": 1}])
        self.assertFalse(Notification.objects.exists())

    def test_home_shows_admin_slides_then_newest_photos(self):
        HeroSlide.objects.create(image="hero_slides/a.jpg", title="Слайд")
        now = timezone.now()
        for n in range(12):
            ProjectPhoto.objects.create(project=self.project, image=f"{n}.jpg", thumb="t.jpg",
                                        approved_at=now + timedelta(minutes=n))
        slides = self.hero()
        self.assertEqual(slides[0]["title"], "Слайд")
        self.assertEqual([s["image"].rsplit("/")[-1] for s in slides[1:]], [f"{n}.jpg" for n in range(11, 1, -1)])

    def test_pending_limit(self):
        self.addCleanup(setattr, views, "PENDING_LIMIT", views.PENDING_LIMIT)
        views.PENDING_LIMIT = 1
        first = self.add().json()["id"]
        self.assertEqual(self.add().status_code, 400)
        self.review([first])
        self.assertEqual(self.add().status_code, 201)

    def test_review_is_logged(self):
        self.review([self.add().json()["id"]])
        actions = ActionLog.objects.filter(model_label="photos.projectphoto").order_by("pk").values_list("action", flat=True)
        self.assertEqual(list(actions), ["create", "update"])
