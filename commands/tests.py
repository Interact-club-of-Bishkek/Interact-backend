from django.test import TestCase
from rest_framework.test import APIClient

from commands.models import Application, Command
from directions.models import VolunteerDirection
from users.models import Volunteer


class CommandApplicationTests(TestCase):
    def setUp(self):
        self.leader = Volunteer.objects.create_user(login="leader", password="x12345678")
        self.other_leader = Volunteer.objects.create_user(login="leader2", password="x12345678")
        direction = VolunteerDirection.objects.create(name="Экология")
        self.command = Command.objects.create(title="Эко", slug="eco", leader=self.leader, direction=direction)
        self.other = Command.objects.create(title="Медиа", slug="media", leader=self.other_leader, direction=direction)

    def test_anonymous_can_apply(self):
        resp = APIClient().post("/commands-applications/", {
            "command_slug": "eco", "answers": '{"1": "Хочу помогать"}',
        })
        self.assertEqual(resp.status_code, 201, resp.data)
        self.assertEqual(Application.objects.get().answers, {"1": "Хочу помогать"})

    def test_unknown_command(self):
        resp = APIClient().post("/commands-applications/", {"command_slug": "nope"})
        self.assertEqual(resp.status_code, 404)

    def test_leader_sees_only_own_command_applications(self):
        Application.objects.create(command=self.command, answers={})
        Application.objects.create(command=self.other, answers={})
        client = APIClient()
        client.force_authenticate(self.leader)
        resp = client.get("/commands-applications/")
        self.assertEqual(resp.status_code, 200)
        results = resp.data["results"] if isinstance(resp.data, dict) else resp.data
        self.assertEqual(len(results), 1)

    def test_only_leader_can_remove_member(self):
        member = Volunteer.objects.create_user(login="member", password="x12345678")
        self.command.volunteers.add(member)
        url = f"/commands/{self.command.id}/remove-volunteer/"

        client = APIClient()
        client.force_authenticate(self.other_leader)
        self.assertEqual(client.post(url, {"volunteer_id": member.id}, format="json").status_code, 403)

        client.force_authenticate(self.leader)
        self.assertEqual(client.post(url, {"volunteer_id": member.id}, format="json").status_code, 200)
        self.assertFalse(self.command.volunteers.filter(id=member.id).exists())
