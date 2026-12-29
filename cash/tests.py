from datetime import timedelta
from io import BytesIO

from django.core.files.storage import default_storage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db.models import ProtectedError
from django.test import TestCase
from django.utils import timezone
from openpyxl import load_workbook
from PIL import Image
from rest_framework.test import APIClient

from logs.models import ActionLog
from projects.models import Project
from users.models import Volunteer

from .models import CashEntry


def photo(kind="PNG"):
    out = BytesIO()
    Image.new("RGB", (30, 40), "white").save(out, kind)
    return SimpleUploadedFile(f"чек.{kind.lower()}", out.getvalue())


class CashTests(TestCase):
    url = "/api/cash/entries/"

    def setUp(self):
        self.president = self.client_for("boss", "president")
        self.project = Project.objects.create(name="Interact Cup", is_published=False)
        self.other = Project.objects.create(name="Плоды добра", is_published=False)

    def client_for(self, login, role="volunteer"):
        client = APIClient()
        client.force_authenticate(Volunteer.objects.create_user(login=login, password="x12345678", name=login, role=role))
        return client

    def add(self, **extra):
        data = {"project": self.project.pk, "kind": "expense", "amount": "150.50", "title": "Вода",
                "date": timezone.localdate(), **extra}
        with self.captureOnCommitCallbacks(execute=True):
            return self.president.post(self.url, data, format="multipart")

    def row(self, project=None):
        return next(p for p in self.president.get("/api/cash/").json() if p["id"] == (project or self.project).pk)

    def test_strangers_see_nothing(self):
        entry = self.add(receipt=photo()).json()["id"]
        paths = ["/api/cash/", self.url, f"{self.url}{entry}/", f"{self.url}{entry}/receipt/", "/api/cash/excel/"]
        for client, code in ((APIClient(), 401), (self.client_for("basist", "basist"), 403), (self.client_for("vol"), 403)):
            for path in paths:
                self.assertEqual(client.get(path).status_code, code, path)
            self.assertEqual(client.post(self.url, {}).status_code, code)
            self.assertEqual(client.delete(f"{self.url}{entry}/").status_code, code)
        for path in paths:
            self.assertEqual(self.president.get(path).status_code, 200, path)

    def test_curator_keeps_only_own_entries(self):
        foreign = self.add(amount="999", receipt=photo()).json()["id"]
        curator = self.client_for("cur", "curator")
        data = {"project": self.project.pk, "kind": "income", "amount": "300", "title": "Билеты",
                "date": timezone.localdate()}
        own = curator.post(self.url, data).json()
        self.assertEqual(own["author"], "cur")
        rows = {row["id"]: row for row in curator.get("/api/cash/").json()}
        self.assertEqual(set(rows), {self.project.pk, self.other.pk})  # выбирать можно из всех проектов
        self.assertEqual([float(rows[self.project.pk][key]) for key in ("income", "expense", "count", "no_receipt")],
                         [300, 0, 1, 0])
        listed = curator.get(self.url, {"project": self.project.pk}).json()
        self.assertEqual([entry["id"] for entry in listed], [own["id"]])
        for path in (f"{self.url}{foreign}/", f"{self.url}{foreign}/receipt/"):
            self.assertEqual(curator.get(path).status_code, 404)
        self.assertEqual(curator.patch(f"{self.url}{foreign}/", {"amount": "1"}).status_code, 404)
        self.assertEqual(curator.delete(f"{self.url}{foreign}/").status_code, 404)
        book = load_workbook(BytesIO(curator.get("/api/cash/excel/").content))
        self.assertEqual([c.value for c in book["Сводка"][5]], ["Interact Cup", 300, 0, 300, 0])
        self.assertEqual([book["Interact Cup"].cell(row, 4).value for row in (5, 6, 7, 8)], [300, 300, 0, 300])
        # Президент видит всё и может поправить
        self.assertEqual((float(self.row()["income"]), float(self.row()["expense"])), (300, 999))
        self.assertEqual(self.president.patch(f"{self.url}{own['id']}/", {"amount": "350"}).json()["author"], "cur")
        self.assertEqual(curator.patch(f"{self.url}{own['id']}/", {"amount": "400"}).status_code, 200)
        self.assertEqual(curator.delete(f"{self.url}{own['id']}/").status_code, 204)

    def test_totals(self):
        self.add(kind="income", amount="1000", title="Спонсор")
        self.add(kind="income", amount="500", title="Билеты")
        self.add(receipt=photo())
        self.add(amount="49.50")
        row = self.row()
        self.assertEqual([float(row[key]) for key in ("income", "expense", "balance")], [1500, 200, 1300])
        self.assertEqual((row["count"], row["no_receipt"]), (4, 1))
        self.assertEqual(float(self.row(self.other)["balance"]), 0)
        self.assertEqual(len(self.president.get(self.url, {"project": self.project.pk}).json()), 4)
        self.assertEqual(self.president.get(self.url, {"project": self.other.pk}).json(), [])

    def test_bad_input(self):
        tomorrow = timezone.localdate() + timedelta(days=1)
        for extra in ({"amount": "0"}, {"amount": "-5"}, {"title": " "}, {"date": tomorrow}, {"kind": "gift"},
                      {"receipt": SimpleUploadedFile("чек.jpg", b"not a photo")}):
            self.assertEqual(self.add(**extra).status_code, 400, extra)
        self.assertFalse(CashEntry.objects.exists())

    def test_receipt_is_private_jpeg_and_is_cleaned_up(self):
        data = self.add(receipt=photo()).json()
        self.assertTrue(data["has_receipt"])
        self.assertNotIn("receipt", data)
        path = f"{self.url}{data['id']}/"
        name = CashEntry.objects.get().receipt.name
        response = self.president.get(f"{path}receipt/")
        self.assertEqual(Image.open(BytesIO(b"".join(response.streaming_content))).format, "JPEG")

        def patch(**values):
            with self.captureOnCommitCallbacks(execute=True):
                return self.president.patch(path, values, format="multipart").json()

        self.assertTrue(patch(title="Сок")["has_receipt"])
        self.assertTrue(default_storage.exists(name))
        self.assertTrue(patch(receipt=photo("JPEG"))["has_receipt"])
        self.assertFalse(default_storage.exists(name))
        name = CashEntry.objects.get().receipt.name
        self.assertFalse(patch(remove_receipt="true")["has_receipt"])
        self.assertFalse(default_storage.exists(name))
        self.assertEqual(self.president.get(f"{path}receipt/").status_code, 404)

        patch(receipt=photo())
        name = CashEntry.objects.get().receipt.name
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(self.president.delete(path).status_code, 204)
        self.assertFalse(default_storage.exists(name))

    def test_entry_stays_in_its_project(self):
        entry = self.add().json()["id"]
        response = self.president.patch(f"{self.url}{entry}/", {"project": self.other.pk})
        self.assertEqual(response.status_code, 400)

    def test_project_with_money_cannot_be_deleted(self):
        self.add()
        with self.assertRaises(ProtectedError):
            self.project.delete()
        self.other.delete()

    def test_changes_are_logged(self):
        entry = self.add().json()["id"]
        self.president.patch(f"{self.url}{entry}/", {"amount": "10"})
        self.president.delete(f"{self.url}{entry}/")
        actions = ActionLog.objects.filter(model_label="cash.cashentry").order_by("pk").values_list("action", flat=True)
        self.assertEqual(list(actions), ["create", "update", "delete"])

    def test_excel(self):
        self.add(kind="income", amount="1000", title="=Спонсор")
        self.add()
        book = load_workbook(BytesIO(self.president.get("/api/cash/excel/").content))
        self.assertEqual(book.sheetnames, ["Сводка", "Interact Cup"])
        self.assertEqual([c.value for c in book["Сводка"][5]], ["Interact Cup", 1000, 150.5, 849.5, 1])
        sheet = book["Interact Cup"]
        self.assertEqual((sheet["C5"].value, sheet["C5"].data_type), ("=Спонсор", "s"))
        self.assertEqual([sheet.cell(row, 4).value for row in range(5, 10)], [1000, 150.5, 1000, 150.5, 849.5])
        for project, sheets in ((self.project.pk, 2), (self.other.pk, 1), ("x", 1)):
            content = self.president.get("/api/cash/excel/", {"project": project}).content
            self.assertEqual(len(load_workbook(BytesIO(content)).sheetnames), sheets)
