from django.test import SimpleTestCase
from django.utils import timezone

from users.schools import parse_birth_year, parse_school
from users.tests_recruitment import URL, RecruitmentCase
from users.models import RecruitmentApplication


class ParseSchoolTests(SimpleTestCase):
    def assertKey(self, key, *texts):
        for text in texts:
            with self.subTest(text=text):
                school = parse_school(text)
                self.assertEqual(school and school.key, key)

    def test_one_school_in_many_spellings(self):
        self.assertKey(
            "n24", "Школа 24", "ОШ24", "OШ 24", "ош №24, 10 класс", "СОШ № 24 11А", "СШ24 9кл", "24 школа 11 класс",
            'школа 24 10 "А" класс', "10 класс, 24 школа", "Школа-гимназия №24, 9 класс", "УВК ШГ №24 10 б класс",
            "№24 орто мектеби, 10-класс", "24", "24, 10 класс", "School 24, grade 10", "Школа номер 24",
            "школа им. Токтогула 24, 8 кл", "учусь в 24-й школе в 10 классе", "shkola 24", "ШКОЛА24 10КЛАСС",
            "школа 24 выпуск 2027", "24 школа, 16 лет", "Школа №24 г. Бишкек", "24 школа 11",
        )

    def test_grade_is_not_taken_for_the_school(self):
        self.assertKey("n5", "10 класс 5 школа", "школа 5, 10 класс", "5 школа 10", "5 школа, 16 лет",
                       "Школа 5 в Бишкеке", "5 школа, 11А")
        self.assertKey("n10", "Школа 10 класс 11", "10 школа 11 класс")

    def test_same_number_in_another_town_is_another_school(self):
        self.assertKey("n1:kant", "школа №1 г. Кант", "Кант, школа 1")
        self.assertKey("n24:osh", "г. Ош, школа 24")

    def test_universities_and_named_schools(self):
        self.assertKey("u:krsu", "КРСУ 1 курс", "Кыргызско-Российский Славянский университет, 1 курс", "КРСУ, г. Ош")
        self.assertKey("u:oshgu", "ОшГУ 3 курс")
        self.assertKey("s:bilimkana", "Билимкана, 10 класс", "Bilimkana 11", 'школа "Билимкана" 9А')
        self.assertNotEqual(parse_school("Колледж №5").key, parse_school("Школа №5").key)
        self.assertNotEqual(parse_school("Лицей КРСУ").key, parse_school("КРСУ").key)

    def test_unclear_answers_are_not_guessed(self):
        self.assertKey(None, "", None, "-", "10", "10 класс", "Закончил школу", "Нигде не учусь")


class ParseBirthYearTests(SimpleTestCase):
    def test_formats(self):
        for text in ("2010-05-17", "17.05.2010", "17 мая 2010", "2010", "17.05.10", "17052010", "20100517", 2010):
            with self.subTest(text=text):
                self.assertEqual(parse_birth_year(text), 2010)

    def test_unclear(self):
        for text in ("", None, "10-05-17", "не скажу", "0000-00-00", str(timezone.localdate())):
            with self.subTest(text=text):
                self.assertIsNone(parse_birth_year(text))


class ApplicationListTests(RecruitmentCase):
    def test_list_has_school_and_birth_year(self):
        study = self.ask("Место учёбы (название школы/университета) и Ваш класс/курс?", "long_text", 6)
        birth = self.ask("Ваша дата рождения (в формате ГГГГ-ММ-ДД)?", "short_text", 7)
        for answers in (self.answers(), {f"q_{study.id}": "ОШ24, 10 класс", f"q_{birth.id}": "2010-05-17"}):
            RecruitmentApplication.objects.create(recruitment=self.recruitment, answers=answers)
        self.login("president")
        clear, empty = self.client.get(URL).data
        self.assertEqual(clear["school"], {"key": "n24", "name": "Школа №24", "number": 24})
        self.assertEqual(clear["birth_year"], 2010)
        self.assertIsNone(empty["school"])
        self.assertIsNone(empty["birth_year"])
