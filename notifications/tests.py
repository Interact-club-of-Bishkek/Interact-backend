import json
from datetime import timedelta
from io import StringIO
from unittest import mock

from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from django.contrib.admin.sites import site
from django.core.management import call_command
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings
from django.utils import timezone
from pywebpush import WebPushException
from rest_framework.test import APIClient

from directions.models import VolunteerDirection
from notifications import services
from notifications.models import Notification, PushSubscription
from projects.models import Project
from users.models import ActivitySubmission, ActivityTask, Volunteer


def make_vapid_key():
    out = StringIO()
    call_command("generate_vapid_key", stdout=out)
    return out.getvalue().strip().removeprefix("VAPID_PRIVATE_KEY=")


KEY = make_vapid_key()


class SyncPool:
    """Вместо фоновых потоков: отправляем сразу."""

    def submit(self, func, *args):
        func(*args)


@override_settings(VAPID_PRIVATE_KEY=KEY)
class PushTestCase(TestCase):
    def setUp(self):
        self.volunteer = Volunteer.objects.create_user(login="vol", password="x12345678")
        self.task = ActivityTask.objects.create(title="Субботник", points=5)
        self.enterContext(mock.patch.object(services, "_pool", SyncPool()))
        self.webpush = self.enterContext(mock.patch.object(services, "webpush"))

    def subscribe(self, volunteer=None, name="a"):
        return PushSubscription.objects.create(volunteer=volunteer or self.volunteer, p256dh="p", auth="a",
                                               endpoint=f"https://web.push.apple.com/{name}")

    def sent(self):
        return [json.loads(call.kwargs["data"]) for call in self.webpush.call_args_list]


class SubscriptionApiTests(PushTestCase):
    url = "/api/push/subscription/"

    def body(self, endpoint="https://fcm.googleapis.com/fcm/send/abc"):
        return {"endpoint": endpoint, "expirationTime": None, "keys": {"p256dh": "p", "auth": "a"}}

    def client_for(self, volunteer):
        client = APIClient()
        client.force_authenticate(volunteer)
        return client

    def test_anonymous_cannot_subscribe(self):
        self.assertEqual(APIClient().post(self.url, self.body(), format="json").status_code, 401)

    def test_device_belongs_to_last_signed_in_person(self):
        other = Volunteer.objects.create_user(login="other", password="x12345678")
        for person in (self.volunteer, self.volunteer, other):
            self.assertEqual(self.client_for(person).post(self.url, self.body(), format="json").status_code, 200)
        self.assertEqual(PushSubscription.objects.get().volunteer, other)

    def test_only_real_push_servers_accepted(self):
        for endpoint in ("http://fcm.googleapis.com/x", "https://localhost/x", "https://db:5432/", "not a url",
                         "https://evil.com/fcm.googleapis.com", "https://fcm.googleapis.com.evil.com/x",
                         "https://fcm.googleapis.com:8000/x", "https://fcm.googleapis.com@evil.com/x"):
            with self.subTest(endpoint=endpoint):
                resp = self.client_for(self.volunteer).post(self.url, self.body(endpoint), format="json")
                self.assertEqual(resp.status_code, 400)

    def test_can_delete_only_own_device(self):
        sub = self.subscribe()
        other = Volunteer.objects.create_user(login="other", password="x12345678")
        self.client_for(other).delete(self.url, {"endpoint": sub.endpoint}, format="json")
        self.assertTrue(PushSubscription.objects.exists())
        self.client_for(self.volunteer).delete(self.url, {"endpoint": sub.endpoint}, format="json")
        self.assertFalse(PushSubscription.objects.exists())


class PushEventsTests(PushTestCase):
    def test_points_notification_on_approval_only_once(self):
        self.subscribe()
        with self.captureOnCommitCallbacks(execute=True):
            sub = ActivitySubmission.objects.create(volunteer=self.volunteer, task=self.task, quantity=2)
        self.assertEqual(self.sent(), [])
        with self.captureOnCommitCallbacks(execute=True):
            sub.status = "approved"
            sub.save()
            sub.save()
        self.assertEqual([(m["title"], m["body"]) for m in self.sent()], [("Начислено баллов: 10", "Субботник")])

    def test_penalty_is_not_announced(self):
        self.subscribe()
        with self.captureOnCommitCallbacks(execute=True):
            ActivitySubmission.objects.create(volunteer=self.volunteer, task=self.task, status="approved",
                                              points_awarded=-3)
        self.assertEqual(self.sent(), [])

    def test_bulk_approval_sends_one_message_per_person(self):
        self.subscribe()
        admin = Volunteer.objects.create_superuser(login="boss", password="x12345678")
        for _ in range(3):
            ActivitySubmission.objects.create(volunteer=self.volunteer, task=self.task)
        client = APIClient()
        client.force_authenticate(admin)
        with self.captureOnCommitCallbacks(execute=True):
            client.post("/api/curator/submissions/approve_all/")
        self.assertEqual([(m["title"], m["body"]) for m in self.sent()],
                         [("Начислено баллов: 15", "Принято отчётов: 3")])

    def test_admin_action_announces_points(self):
        self.subscribe()
        admin = Volunteer.objects.create_superuser(login="boss", password="x12345678")
        ActivitySubmission.objects.create(volunteer=self.volunteer, task=self.task)
        request = RequestFactory().post("/")
        request.user = admin
        with self.captureOnCommitCallbacks(execute=True):
            site._registry[ActivitySubmission].approve_selected(request, ActivitySubmission.objects.all())
        self.assertEqual(len(self.sent()), 1)

    def test_new_project_goes_to_everyone_but_edits_do_not(self):
        self.subscribe()
        self.subscribe(Volunteer.objects.create_user(login="b", password="x12345678"), "b")
        self.subscribe(Volunteer.objects.create_user(login="c", password="x12345678", is_active=False), "c")
        start = timezone.now() + timedelta(days=1)
        with self.captureOnCommitCallbacks(execute=True):
            project = Project.objects.create(name="Турнир", title="т", slug="turnir", image="x.png", category="sport",
                                             phone_number="1", address="Бишкек", time_start=start, time_end=start)
            project.save()
        self.assertEqual([m["url"] for m in self.sent()], ["/projects/turnir/"] * 2)

    def test_gone_device_is_removed_and_others_still_get_message(self):
        self.subscribe(name="gone")
        self.subscribe(name="alive")
        self.webpush.side_effect = [WebPushException("x", response=mock.Mock(status_code=410)), None]
        with self.captureOnCommitCallbacks(execute=True):
            services.send(Volunteer.objects.all(), "Привет")
        self.assertEqual(self.webpush.call_count, 2)
        self.assertEqual(PushSubscription.objects.get().endpoint, "https://web.push.apple.com/alive")

    @override_settings(VAPID_PRIVATE_KEY="")
    def test_disabled_without_key(self):
        self.subscribe()
        with self.captureOnCommitCallbacks(execute=True):
            services.send(Volunteer.objects.all(), "x")
        self.assertEqual(self.sent(), [])
        self.assertEqual(Notification.objects.get().title, "x")  # во вкладке видно и без push
        self.assertNotContains(self.client.get("/cabinet/"), "push-key")


class NotificationsTabTests(PushTestCase):
    url = "/api/notifications/"

    def setUp(self):
        super().setUp()
        self.other = Volunteer.objects.create_user(login="other", password="x12345678")
        self.api = APIClient()
        self.api.force_authenticate(self.volunteer)

    def test_requires_sign_in(self):
        self.assertEqual(APIClient().get(self.url).status_code, 401)
        self.assertEqual(APIClient().post(self.url, {"up_to": 1}).status_code, 401)

    def test_points_appear_without_push_and_only_for_the_owner(self):
        ActivitySubmission.objects.create(volunteer=self.volunteer, task=self.task, status="approved")
        services.send(Volunteer.objects.filter(pk=self.other.pk), "Чужое")
        data = self.api.get(self.url).json()
        self.assertEqual(data["unread"], 1)
        self.assertEqual([(i["title"], i["text"]) for i in data["items"]], [("Начислено баллов: 5", "Субботник")])

    def test_read_marks_only_own_and_only_shown(self):
        everyone = Volunteer.objects.all()
        services.send(everyone, "Первое")
        shown = self.api.get(self.url).json()["items"][0]["id"]
        services.send(everyone, "Второе")
        self.assertEqual(self.api.post(self.url, {"up_to": shown}).status_code, 204)
        data = self.api.get(self.url).json()
        self.assertEqual([(i["title"], i["is_read"]) for i in data["items"]], [("Второе", False), ("Первое", True)])
        self.assertEqual(data["unread"], 1)
        self.assertFalse(Notification.objects.filter(volunteer=self.other, is_read=True).exists())
        self.assertEqual(self.api.post(self.url, {"up_to": "x"}).status_code, 400)
        self.assertEqual(self.api.post(self.url, {}).status_code, 400)

    def test_old_notifications_are_removed(self):
        services.send(Volunteer.objects.all(), "Старое")
        Notification.objects.update(created_at=timezone.now() - services.KEEP - timedelta(days=1))
        services.send(Volunteer.objects.all(), "Новое")
        self.assertEqual(set(Notification.objects.values_list("title", flat=True)), {"Новое"})


class AnnouncementTests(PushTestCase):
    url = "/api/notifications/send/"

    def setUp(self):
        super().setUp()
        self.sport = VolunteerDirection.objects.create(name="Спорт")
        self.media = VolunteerDirection.objects.create(name="Медиа")
        self.volunteer.direction.add(self.sport)
        other = Volunteer.objects.create_user(login="other", password="x12345678")
        other.direction.add(self.media)
        Volunteer.objects.create_user(login="newcomer", password="x12345678")  # ещё не принят в клуб
        self.president = Volunteer.objects.create_user(login="boss", password="x12345678", role="president")

    def send(self, person, **data):
        client = APIClient()
        client.force_authenticate(person)
        with self.captureOnCommitCallbacks(execute=True):
            return client.post(self.url, data, format="json")

    def received(self):
        return sorted(Notification.objects.values_list("volunteer__login", flat=True))

    def test_whole_club(self):
        self.subscribe()
        resp = self.send(self.president, title="Сбор вещей", text="До пятницы", direction=None)
        self.assertEqual((resp.status_code, resp.json()), (201, {"sent": 2}))
        self.assertEqual(self.received(), ["other", "vol"])
        self.assertEqual([(m["title"], m["body"]) for m in self.sent()], [("Сбор вещей", "До пятницы")])

    def test_one_direction(self):
        self.assertEqual(self.send(self.president, title="Матч", direction=self.sport.pk).json(), {"sent": 1})
        self.assertEqual(self.received(), ["vol"])

    def test_only_president_and_only_valid(self):
        curator = Volunteer.objects.create_user(login="cur", password="x12345678", role="curator")
        for person in (self.volunteer, curator):
            self.assertEqual(self.send(person, title="x").status_code, 403)
        for data in ({"title": " "}, {"title": "x" * 101}, {"title": "x", "direction": 999}):
            self.assertEqual(self.send(self.president, **data).status_code, 400)
        self.assertEqual(self.received(), [])


class PushKeyTests(SimpleTestCase):
    @override_settings(VAPID_PRIVATE_KEY=KEY)
    def test_message_is_really_encrypted_and_signed(self):
        """Без подмены webpush: ключ из команды подходит, запрос уходит на адрес устройства."""
        phone = ec.generate_private_key(ec.SECP256R1()).public_key().public_bytes(
            Encoding.X962, PublicFormat.UncompressedPoint)
        import base64
        target = {"pk": 1, "volunteer_id": 1, "endpoint": "https://web.push.apple.com/x",
                  "p256dh": base64.urlsafe_b64encode(phone).decode(), "auth": base64.urlsafe_b64encode(b"a" * 16).decode()}
        with mock.patch("requests.post", return_value=mock.Mock(status_code=201)) as post, \
                self.assertNoLogs("notifications.services"):
            services._deliver(target, '{"title": "Привет"}')
        self.assertEqual(post.call_args.args[0], target["endpoint"])
        self.assertIn(services.public_key(), post.call_args.kwargs["headers"]["authorization"])
        self.assertNotIn("Привет".encode(), post.call_args.kwargs["data"])
