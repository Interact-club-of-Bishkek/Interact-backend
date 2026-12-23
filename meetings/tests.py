from datetime import timedelta
from unittest import mock

from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from directions.models import VolunteerDirection
from meetings.models import Meeting, MeetingResponse
from notifications.services import club_members
from users.models import Volunteer


class MeetingTests(TestCase):
    def setUp(self):
        self.president = self.person("president", role="president")
        self.curator = self.person("curator", role="curator")
        self.sport = VolunteerDirection.objects.create(name="Спорт", responsible=self.curator)
        self.media = VolunteerDirection.objects.create(name="Медиа")
        self.anna = self.person("anna", self.sport)
        self.bek = self.person("bek", self.media)
        self.stranger = self.person("stranger")  # зарегистрировался, но в клуб не принят
        self.send = self.enterContext(mock.patch("meetings.views.send"))

    def person(self, login, direction=None, **extra):
        user = Volunteer.objects.create_user(login=login, password="x12345678", name=login.title(), **extra)
        if direction:
            user.direction.add(direction)
        return user

    def api(self, user):
        client = APIClient()
        client.force_authenticate(user)
        return client

    def meeting(self, **extra):
        now = timezone.now()
        defaults = dict(title="Общее", place="Офис", starts_at=now + timedelta(days=3),
                        respond_until=now + timedelta(days=2))
        return Meeting.objects.create(**{**defaults, **extra})

    def body(self, start=3, deadline=2, **extra):
        now = timezone.now()
        return {"title": "Общее", "place": "Офис", "starts_at": now + timedelta(days=start),
                "respond_until": now + timedelta(days=deadline), **extra}

    def respond(self, user, meeting, **body):
        return self.api(user).post(f"/api/meetings/{meeting.pk}/respond/", body, format="json")

    # --- объявление ---

    def test_only_president_announces(self):
        for user in (self.anna, self.curator):
            self.assertEqual(self.api(user).post("/api/meetings/", self.body(), format="json").status_code, 403)
        self.assertEqual(APIClient().post("/api/meetings/", self.body(), format="json").status_code, 401)
        resp = self.api(self.president).post("/api/meetings/", self.body(), format="json")
        self.assertEqual(resp.status_code, 201)
        self.assertEqual(Meeting.objects.get().created_by, self.president)
        self.assertEqual(self.send.call_count, 1)

    def test_form_time_is_bishkek_time(self):
        body = self.body(starts_at="2099-01-10T15:00", respond_until="2099-01-09T18:00")
        self.api(self.president).post("/api/meetings/", body, format="json")
        self.assertEqual(Meeting.objects.get().starts_at.isoformat(), "2099-01-10T09:00:00+00:00")

    def test_deadline_must_be_in_future_and_before_start(self):
        for start, deadline in ((3, -1), (3, 4)):
            resp = self.api(self.president).post("/api/meetings/", self.body(start, deadline), format="json")
            self.assertEqual(resp.status_code, 400)

    def test_invited_people(self):
        self.assertEqual(set(self.meeting().invited()), {self.anna, self.bek})
        self.assertEqual(set(self.meeting(direction=self.sport).invited()), {self.anna})

    def test_curators_are_not_invited_but_get_other_messages(self):
        self.curator.direction.add(self.sport)
        meeting = self.meeting(direction=self.sport)
        self.assertNotIn(self.curator, meeting.invited())
        self.assertEqual(self.api(self.curator).get("/api/meetings/").json(), [])
        self.assertEqual(self.respond(self.curator, meeting, will_attend=True).status_code, 403)
        self.assertIn(self.curator, club_members(self.sport.pk))

    # --- ответ ---

    def test_answer_can_be_changed_until_deadline(self):
        meeting = self.meeting()
        self.assertEqual(self.respond(self.anna, meeting, will_attend=False, reason="Экзамен").status_code, 200)
        self.assertEqual(self.respond(self.anna, meeting, will_attend=True).status_code, 200)
        answer = MeetingResponse.objects.get()
        self.assertEqual((answer.will_attend, answer.reason), (True, ""))
        self.assertTrue(self.api(self.anna).get("/api/meetings/").json()[0]["my_answer"]["will_attend"])

    def test_refusal_needs_reason(self):
        for reason in ("", "   "):
            self.assertEqual(self.respond(self.anna, self.meeting(), will_attend=False, reason=reason).status_code, 400)

    def test_no_answers_after_deadline_or_cancellation(self):
        late = self.meeting(respond_until=timezone.now() - timedelta(minutes=1))
        for meeting in (late, self.meeting(is_cancelled=True)):
            self.assertEqual(self.respond(self.anna, meeting, will_attend=True).status_code, 400)
        self.assertFalse(MeetingResponse.objects.exists())

    def test_other_direction_neither_sees_nor_answers(self):
        meeting = self.meeting(direction=self.sport)
        self.assertEqual(self.api(self.bek).get("/api/meetings/").json(), [])
        self.assertEqual(self.respond(self.bek, meeting, will_attend=True).status_code, 403)

    # --- списки ---

    def test_president_sees_everyone_and_curator_only_own_direction(self):
        self.person("teamlead", role="teamlead")
        meeting = self.meeting()
        self.respond(self.anna, meeting, will_attend=False, reason="Экзамен")
        self.respond(self.bek, meeting, will_attend=True)
        url = f"/api/meetings/{meeting.pk}/responses/"

        def row(name, reason=""):
            return {"name": name, "reason": reason}

        sport = {"direction": "Спорт", "going": [], "not_going": [row("Anna", "Экзамен")],
                 "silent": []}
        self.assertEqual(self.api(self.president).get(url).json(), [
            {"direction": "Медиа", "going": [row("Bek")], "not_going": [], "silent": []},
            sport,
            {"direction": "Без направления", "going": [], "not_going": [], "silent": [row("Teamlead")]},
        ])
        self.assertEqual(self.api(self.curator).get(url).json(), [sport])

        counts = self.api(self.curator).get("/api/meetings/manage/").json()[0]
        self.assertEqual((counts["going"], counts["not_going"], counts["silent"]), (0, 1, 0))

    def test_person_in_two_directions_is_listed_in_both_but_counted_once(self):
        self.anna.direction.add(self.media)
        meeting = self.meeting()
        self.respond(self.anna, meeting, will_attend=True)
        api = self.api(self.president)
        lists = api.get(f"/api/meetings/{meeting.pk}/responses/").json()
        self.assertEqual([g["direction"] for g in lists if g["going"]], ["Медиа", "Спорт"])
        self.assertEqual(api.get("/api/meetings/manage/").json()[0]["going"], 1)
        # куратор «Спорта» не видит чужое направление, даже если человек состоит и в нём
        own = self.api(self.curator).get(f"/api/meetings/{meeting.pk}/responses/").json()
        self.assertEqual([g["direction"] for g in own], ["Спорт"])

    def test_volunteer_cannot_see_lists(self):
        meeting = self.meeting()
        for url in ("/api/meetings/manage/", f"/api/meetings/{meeting.pk}/responses/"):
            self.assertEqual(self.api(self.anna).get(url).status_code, 403)

    def test_curator_does_not_see_other_direction_meeting(self):
        self.meeting(direction=self.media)
        self.assertEqual(self.api(self.curator).get("/api/meetings/manage/").json(), [])

    def test_cancel(self):
        meeting = self.meeting()
        url = f"/api/meetings/{meeting.pk}/cancel/"
        self.assertEqual(self.api(self.curator).post(url).status_code, 403)
        for _ in range(2):
            self.assertEqual(self.api(self.president).post(url).status_code, 200)
        meeting.refresh_from_db()
        self.assertTrue(meeting.is_cancelled)
        self.assertEqual(self.send.call_count, 1)
