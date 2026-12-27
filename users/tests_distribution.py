import random
from itertools import product

from django.test import SimpleTestCase, TestCase
from rest_framework.test import APIClient

from directions.models import VolunteerDirection
from users.distribution import distribute_evenly
from users.models import AppSettings, Volunteer


def make_user(login, role="volunteer", **extra):
    return Volunteer.objects.create_user(login=login, password="pass12345", role=role, **extra)


def client_for(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


def sizes(result, direction_ids):
    return sorted(list(result.values()).count(d) for d in direction_ids)


class DistributeEvenlyTests(SimpleTestCase):
    def test_sizes_differ_by_at_most_one_even_when_everyone_wants_the_same(self):
        for people, expected in ((12, [3, 3, 3, 3]), (14, [3, 3, 4, 4]), (3, [0, 1, 1, 1])):
            with self.subTest(people=people):
                result = distribute_evenly({v: [1, 2] for v in range(people)}, [1, 2, 3, 4])
                self.assertEqual(sizes(result, [1, 2, 3, 4]), expected)

    def test_first_wish_wins_when_there_is_room(self):
        wishes = {1: [4, 1, 2, 3], 2: [3, 1, 2, 4], 3: [2, 1, 3, 4], 4: [1, 2, 3, 4]}
        self.assertEqual(distribute_evenly(wishes, [1, 2, 3, 4]), {1: 4, 2: 3, 3: 2, 4: 1})

    def test_nobody_misses_wishes_when_everyone_can_be_placed(self):
        # Второй согласен только на 1, значит первый должен уступить и пойти в своё второе желание
        for _ in range(20):
            self.assertEqual(distribute_evenly({1: [1, 2], 2: [1]}, [1, 2]), {1: 2, 2: 1})

    def test_people_without_wishes_fill_free_places(self):
        result = distribute_evenly({1: [], 2: [], 3: [1], 4: [1]}, [1, 2])
        self.assertEqual((result[3], result[4]), (1, 1))
        self.assertEqual((result[1], result[2]), (2, 2))

    def test_result_is_as_good_as_full_search(self):
        def score(wishes, assigned):
            ranks = [w.index(assigned[v]) if assigned[v] in w else None for v, w in wishes.items()]
            return ranks.count(None), sum(r for r in ranks if r is not None)

        rng = random.Random(7)
        dirs = [1, 2, 3]
        for people in (4, 5, 6) * 5:
            wishes = {v: rng.sample(dirs, rng.randint(1, 2)) for v in range(people)}
            best = min(
                score(wishes, dict(enumerate(combo)))
                for combo in product(dirs, repeat=people)
                if max(map(combo.count, dirs)) - min(map(combo.count, dirs)) <= 1
            )
            self.assertEqual(score(wishes, distribute_evenly(wishes, dirs)), best)

    def test_unknown_direction_in_wishes_is_ignored(self):
        self.assertEqual(distribute_evenly({1: [99, 2]}, [1, 2]), {1: 2})


class WishesApiTests(TestCase):
    def setUp(self):
        self.settings = AppSettings.get_settings()
        self.settings.is_direction_selection_open = True
        self.settings.save()
        self.dirs = [VolunteerDirection.objects.create(name=f"Н{i}").id for i in range(6)]
        self.vol = make_user("vol", name="Аня")
        self.bailiff = client_for(make_user("bailiff", role="bailiff_base"))

    def save(self, ids, user=None):
        return client_for(user or self.vol).post("/api/preferences/", {"directions": ids}, format="json")

    def saved(self):
        return client_for(self.vol).get("/api/preferences/").data["preferred"]

    def test_wish_order_is_kept_and_can_be_changed(self):
        d = self.dirs
        for order in ([d[5], d[2], d[4], d[0]], [d[0], d[2], d[4], d[5]], [d[4], d[5], d[1], d[0]]):
            resp = self.save(order)
            self.assertEqual(resp.status_code, 200, resp.data)
            self.assertEqual(list(resp.data["saved"]), order)
            self.assertEqual(self.saved(), order)

    def test_exactly_four_different_wishes_are_required(self):
        d = self.dirs
        self.save(d[:4])
        for bad in ([], d[:3], d[:5], [d[0], d[0], d[1], d[2]], [d[0], d[1], d[2], 9999], "1234", ["a", 1, 2, 3], None):
            with self.subTest(bad=bad):
                self.assertEqual(self.save(bad).status_code, 400)
        self.assertEqual(self.saved(), d[:4])

    def test_fewer_wishes_when_club_has_fewer_directions(self):
        VolunteerDirection.objects.filter(id__in=self.dirs[3:]).delete()
        self.assertEqual(self.save(self.dirs[2::-1]).status_code, 200)

    def test_closed_selection_rejects_wishes(self):
        AppSettings.objects.update(is_direction_selection_open=False)
        self.assertEqual(self.save(self.dirs[:4]).status_code, 403)

    def test_generate_gives_first_wish_and_returns_wish_names_in_order(self):
        d = self.dirs
        self.save([d[5], d[2], d[4], d[0]])
        for url in ("/api/generate_distribution/", "/api/apply_distribution/"):
            row = self.bailiff.get(url).data["distribution"][0]
            self.assertEqual(row["preferred_directions"], ["Н5", "Н2", "Н4", "Н0"], url)
        row = self.bailiff.get("/api/generate_distribution/").data["distribution"][0]
        self.assertEqual(row["assigned_direction_id"], d[5])

    def test_generate_is_even_and_skips_inactive_and_staff(self):
        for i in range(12):
            self.save(self.dirs[:4], make_user(f"v{i}"))
        make_user("off", is_active=False)
        make_user("cur", role="curator")
        data = self.bailiff.get("/api/generate_distribution/").data
        self.assertEqual(len(data["distribution"]), 13)
        self.assertEqual(sorted(data["counts"].values()), [2, 2, 2, 2, 2, 3])


class OwnDirectionTests(TestCase):
    def setUp(self):
        self.a = VolunteerDirection.objects.create(name="А")
        self.b = VolunteerDirection.objects.create(name="Б")
        self.vol = make_user("vol")

    def patch(self, user, ids, url="/api/profile/"):
        return client_for(user).patch(url, {"direction": ids, "name": "Новое имя"}, format="json")

    def test_newcomer_picks_first_direction(self):
        self.assertEqual(self.patch(self.vol, [self.a.id]).status_code, 200)
        self.assertEqual(list(self.vol.direction.all()), [self.a])

    def test_newcomer_cannot_pick_several(self):
        self.assertEqual(self.patch(self.vol, [self.a.id, self.b.id]).status_code, 400)
        self.assertFalse(self.vol.direction.exists())

    def test_volunteer_cannot_change_own_direction(self):
        self.vol.direction.add(self.a)
        for url in ("/api/profile/", f"/api/volunteers/{self.vol.id}/"):
            for ids in ([self.b.id], []):
                with self.subTest(url=url, ids=ids):
                    resp = self.patch(self.vol, ids, url)
                    self.assertEqual(resp.status_code, 200, resp.data)
                    self.assertEqual(resp.data["direction"], [self.a.id])
                    self.assertEqual(resp.data["name"], "Новое имя")

    def test_management_can_change_directions(self):
        self.vol.direction.add(self.a)
        admin = make_user("admin", role="admin")
        resp = self.patch(admin, [self.b.id], f"/api/volunteers/{self.vol.id}/")
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual(list(self.vol.direction.all()), [self.b])
