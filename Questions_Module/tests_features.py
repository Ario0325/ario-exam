import csv
import io

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from Accounts_Module.models import User

from .csv_import import HEADERS, parse_csv, template_csv
from .models import QuestionTemplate


def make_csv(rows, header=None):
    header = header or HEADERS
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(header)
    for row in rows:
        writer.writerow(row)
    data = ("\ufeff" + buffer.getvalue()).encode("utf-8")
    return SimpleUploadedFile("questions.csv", data, content_type="text/csv")


def row(**values):
    return [values.get(name, "") for name in HEADERS]


class QuestionCSVTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.teacher = User.objects.create_user(
            email="csv.teacher@test.local",
            password="TestPass1404!",
            full_name="معلم CSV",
            role=User.Role.TEACHER,
        )
        cls.other_teacher = User.objects.create_user(
            email="csv.other@test.local",
            password="TestPass1404!",
            full_name="معلم دیگر",
            role=User.Role.TEACHER,
        )
        cls.student = User.objects.create_user(
            email="csv.student@test.local",
            password="TestPass1404!",
            full_name="دانشجوی CSV",
            role=User.Role.STUDENT,
        )

    def test_template_downloads_as_utf8_csv_that_imports_cleanly(self):
        self.client.force_login(self.teacher)
        response = self.client.get(reverse("questions:csv_template"))
        self.assertEqual(response.status_code, 200)
        self.assertIn("text/csv", response["Content-Type"])
        self.assertIn("attachment", response["Content-Disposition"])
        content = response.content.decode("utf-8")
        self.assertTrue(content.startswith("\ufeff"))
        self.assertIn("type", content.splitlines()[0])
        valid, errors = parse_csv(content)
        self.assertEqual(errors, [])
        self.assertGreaterEqual(len(valid), 5)
        types = {item["raw"]["type"] for item in valid}
        self.assertIn("single", types)
        self.assertIn("truefalse", types)

    def test_template_download_is_teacher_only(self):
        self.client.force_login(self.student)
        self.assertEqual(
            self.client.get(reverse("questions:csv_template")).status_code, 403
        )

    def test_import_creates_bank_questions_from_mixed_types(self):
        upload = make_csv(
            [
                row(
                    type="تک‌گزینه‌ای",
                    stem="پایتخت ایران کدام شهر است؟",
                    topic="جغرافیا",
                    points="4",
                    options="تهران|اصفهان|شیراز",
                    correct="1",
                    explanation="تهران پایتخت ایران است.",
                ),
                row(
                    type="truefalse",
                    stem="خورشید یک ستاره است.",
                    correct="درست",
                    points="2",
                ),
                row(
                    type="fill",
                    stem="آب در دمای __ درجه می‌جوشد.",
                    accepts="۱۰۰|صد",
                    points="3",
                ),
                row(
                    type="numeric",
                    stem="حاصل ۶ ضربدر ۷ چند است؟",
                    value="42",
                    tolerance="0.5",
                    unit="واحد",
                    points="3",
                ),
                row(
                    type="short",
                    stem="نام پایتخت ژاپن؟",
                    accepts="توکیو|Tokyo",
                    points="2",
                ),
                row(
                    type="matching",
                    stem="هر کشور را به پایتختش وصل کن.",
                    pairs="فرانسه=>پاریس|ژاپن=>توکیو",
                    points="4",
                ),
                row(
                    type="ordering",
                    stem="مراحل را مرتب کن.",
                    items="اول|دوم|سوم",
                    points="3",
                ),
                row(
                    type="essay",
                    stem="دلایل گرمایش زمین را توضیح بده.",
                    guide="به گازهای گلخانه‌ای اشاره کن.",
                    min_words="20",
                    points="6",
                ),
            ]
        )
        self.client.force_login(self.teacher)
        response = self.client.post(
            reverse("questions:csv_import"), {"file": upload}
        )
        report = self.client.session.get("csv_import_report")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], reverse("questions:bank"))
        self.assertEqual(QuestionTemplate.objects.filter(teacher=self.teacher).count(), 8)
        self.assertEqual(report["created"], 8)
        self.assertEqual(report["failed"], 0)

        single = QuestionTemplate.objects.get(teacher=self.teacher, type="single")
        self.assertEqual(single.stem, "پایتخت ایران کدام شهر است؟")
        self.assertEqual(single.topic, "جغرافیا")
        self.assertEqual(single.points, 4)
        correct_ids = [option["id"] for option in single.payload["options"]]
        self.assertEqual(single.answer_key["correct_id"], correct_ids[0])
        self.assertEqual(len(single.payload["options"]), 3)
        truefalse = QuestionTemplate.objects.get(teacher=self.teacher, type="truefalse")
        self.assertTrue(truefalse.answer_key["value"])
        matching = QuestionTemplate.objects.get(teacher=self.teacher, type="matching")
        self.assertEqual(len(matching.payload["left"]), 2)

        bank = self.client.get(reverse("questions:bank"))
        self.assertEqual(bank.status_code, 200)
        self.assertContains(bank, "سؤال اضافه شد")

    def test_invalid_rows_are_reported_and_valid_rows_still_import(self):
        upload = make_csv(
            [
                row(type="single", stem="سؤال درست", options="الف|ب", correct="2"),
                row(type="single", stem="", options="الف|ب", correct="1"),
                row(type="single", stem="دو گزینه نیست", options="فقط یکی", correct="1"),
                row(type="unknown-type", stem="نوع ناشناخته"),
                row(type="numeric", stem="عدد نامعتبر", value="خیلی زیاد"),
                row(type="single", stem="گزینه‌ی درست ناموجود", options="الف|ب", correct="5"),
            ]
        )
        self.client.force_login(self.teacher)
        response = self.client.post(
            reverse("questions:csv_import"), {"file": upload}
        )
        report = self.client.session.get("csv_import_report")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], reverse("questions:bank"))
        self.assertEqual(QuestionTemplate.objects.count(), 1)
        self.assertEqual(report["created"], 1)
        self.assertEqual(report["failed"], 5)
        error_rows = [error["row"] for error in report["errors"]]
        self.assertEqual(error_rows, [3, 4, 5, 6, 7])

        bank = self.client.get(reverse("questions:bank"))
        self.assertContains(bank, "ردیف")
        self.assertContains(bank, "رد شد")

    def test_import_accepts_semicolon_delimited_file(self):
        buffer = io.StringIO()
        writer = csv.writer(buffer, delimiter=";")
        writer.writerow(["type", "stem", "options", "correct", "points"])
        writer.writerow(["single", "با نقطه‌ویرگول", "بله|خیر", "1", "5"])
        upload = SimpleUploadedFile(
            "semi.csv", buffer.getvalue().encode("utf-8"), content_type="text/csv"
        )
        self.client.force_login(self.teacher)
        self.client.post(reverse("questions:csv_import"), {"file": upload})
        self.assertEqual(QuestionTemplate.objects.count(), 1)

    def test_import_handles_empty_and_oversized_files(self):
        self.client.force_login(self.teacher)
        empty = SimpleUploadedFile("empty.csv", b"", content_type="text/csv")
        response = self.client.post(reverse("questions:csv_import"), {"file": empty})
        report = self.client.session.get("csv_import_report")
        self.assertRedirects(response, reverse("questions:bank"))
        self.assertEqual(report["created"], 0)
        self.assertTrue(report["errors"])

        big = SimpleUploadedFile(
            "big.csv", b"a" * (1024 * 1024 + 10), content_type="text/csv"
        )
        response = self.client.post(reverse("questions:csv_import"), {"file": big})
        self.assertRedirects(response, reverse("questions:bank"))
        self.assertNotIn("csv_import_report", self.client.session)
        self.assertEqual(QuestionTemplate.objects.count(), 0)

    def test_import_without_file_shows_error(self):
        self.client.force_login(self.teacher)
        response = self.client.post(reverse("questions:csv_import"), {})
        self.assertRedirects(response, reverse("questions:bank"))
        self.assertEqual(QuestionTemplate.objects.count(), 0)

    def test_import_is_teacher_only(self):
        upload = make_csv([row(type="truefalse", stem="درست است.", correct="درست")])
        self.client.force_login(self.student)
        response = self.client.post(reverse("questions:csv_import"), {"file": upload})
        self.assertEqual(response.status_code, 403)
        self.assertEqual(QuestionTemplate.objects.count(), 0)

    def test_template_csv_has_header_and_rows(self):
        text = template_csv()
        self.assertTrue(text.startswith("\ufeff"))
        valid, errors = parse_csv(text)
        self.assertEqual(errors, [])
        self.assertEqual(len(valid), 10)
