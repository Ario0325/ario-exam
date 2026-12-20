import json
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from django.utils import timezone

from Accounts_Module.models import User
from Attempts_Module.models import Attempt
from Exams_Module.models import Exam

from .grading import grade_question, normalize
from .models import Question, QuestionTemplate
from .payloads import build_payload


def _question(qtype, data, points=5):
    payload, answer_key = build_payload(dict(data, type=qtype))
    return Question(
        type=qtype,
        payload=payload,
        answer_key=answer_key,
        points=points,
        stem="سؤال آزمایشی",
    )


class PayloadTests(SimpleTestCase):
    def test_single_options_and_key(self):
        payload, key = build_payload(
            {
                "type": "single",
                "options": [{"text": "الف", "correct": True}, {"text": "ب"}],
            }
        )
        self.assertEqual(payload["options"][0], {"id": "o1", "text": "الف"})
        self.assertEqual(key, {"correct_id": "o1"})

    def test_multi_requires_correct_option(self):
        with self.assertRaises(ValidationError):
            build_payload(
                {
                    "type": "multi",
                    "options": [{"text": "الف"}, {"text": "ب"}],
                }
            )

    def test_truefalse_defaults_labels(self):
        payload, key = build_payload({"type": "truefalse", "answer": "درست"})
        self.assertEqual(payload["labels"], ["درست", "نادرست"])
        self.assertTrue(key["value"])

    def test_fill_builds_one_blank_per_list(self):
        payload, key = build_payload(
            {"type": "fill", "accepts": [["یک", "۱"], ["دو"]]}
        )
        self.assertEqual(payload["blanks"], 2)
        self.assertEqual(key["accepts"], [["یک", "۱"], ["دو"]])

    def test_numeric_tolerance_is_absolute(self):
        _, key = build_payload(
            {"type": "numeric", "value": "7", "tolerance": "-0.5", "unit": "عدد"}
        )
        self.assertEqual(key, {"value": 7.0, "tolerance": 0.5})

    def test_matching_and_ordering_keys(self):
        _, matching = build_payload(
            {
                "type": "matching",
                "pairs": [
                    {"left": "a", "right": "1"},
                    {"left": "b", "right": "2"},
                ],
            }
        )
        self.assertEqual(matching["right_ids"], ["r1", "r2"])
        _, ordering = build_payload({"type": "ordering", "items": ["یک", "دو"]})
        self.assertEqual(ordering["order"], ["i1", "i2"])

    def test_student_payload_never_contains_answer_key(self):
        question = _question(
            "single",
            {
                "stem": "مشتق x چیست؟",
                "options": [{"text": "1", "correct": True}, {"text": "x"}],
            },
        )
        payload = question.student_payload()
        self.assertNotIn("correct_id", payload)
        self.assertNotIn("answer_key", payload)
        self.assertNotIn("correct", payload["options"][0])


class GradingTests(SimpleTestCase):
    def test_single(self):
        question = _question(
            "single",
            {
                "options": [{"text": "الف", "correct": True}, {"text": "ب"}],
            },
        )
        self.assertEqual(grade_question(question, "o1"), (True, 5))
        self.assertEqual(grade_question(question, "o2")[0], False)

    def test_multi_requires_exact_set(self):
        question = _question(
            "multi",
            {
                "options": [
                    {"text": "الف", "correct": True},
                    {"text": "ب", "correct": True},
                    {"text": "ج"},
                ],
            },
        )
        self.assertTrue(grade_question(question, ["o1", "o2"])[0])
        self.assertFalse(grade_question(question, ["o1"])[0])
        self.assertFalse(grade_question(question, ["o1", "o2", "o3"])[0])

    def test_truefalse_accepts_persian_words(self):
        question = _question("truefalse", {"answer": True})
        self.assertTrue(grade_question(question, "درست")[0])
        self.assertFalse(grade_question(question, False)[0])

    def test_fill_normalizes_digits_and_arabic_letters(self):
        question = _question("fill", {"accepts": ["3x^2", "شيء"]})
        self.assertTrue(grade_question(question, [" 3x^2 "])[0])
        self.assertTrue(grade_question(question, ["3x^2"])[0])
        self.assertFalse(grade_question(question, ["3x^3"])[0])
        self.assertEqual(normalize("كتاب"), "کتاب")

    def test_numeric_tolerance(self):
        question = _question(
            "numeric", {"value": 7, "tolerance": 0.1, "unit": "عدد"}
        )
        self.assertTrue(grade_question(question, "7.05")[0])
        self.assertTrue(grade_question(question, "۷")[0])
        self.assertFalse(grade_question(question, "7.2")[0])

    def test_short_manual_without_accepts(self):
        question = _question("short", {"accepts": [], "max_length": 100})
        self.assertEqual(grade_question(question, "هر پاسخی"), (None, None))

    def test_short_with_accepts(self):
        question = _question("short", {"accepts": ["12", "۱۲"]})
        self.assertTrue(grade_question(question, "۱۲")[0])

    def test_essay_is_manual(self):
        question = _question("essay", {"guide": "راهنما", "min_words": 20})
        self.assertEqual(grade_question(question, "متن پاسخ"), (None, None))

    def test_matching(self):
        question = _question(
            "matching",
            {
                "pairs": [
                    {"left": "a", "right": "1"},
                    {"left": "b", "right": "2"},
                ]
            },
        )
        self.assertTrue(grade_question(question, ["r1", "r2"])[0])
        self.assertFalse(grade_question(question, ["r2", "r1"])[0])

    def test_ordering(self):
        question = _question("ordering", {"items": ["یک", "دو", "سه"]})
        self.assertTrue(grade_question(question, ["i1", "i2", "i3"])[0])
        self.assertFalse(grade_question(question, ["i3", "i2", "i1"])[0])

    def test_upload_is_manual(self):
        question = _question("upload", {"exts": ["pdf"], "maxSize": 2})
        self.assertEqual(grade_question(question, {"name": "answer.pdf"}), (None, None))

    def test_ordering_awards_partial_credit(self):
        question = _question(
            "ordering", {"items": ["یک", "دو", "سه", "چهار"]}, points=8
        )
        correct, points = grade_question(question, ["i1", "i2", "i4", "i3"])
        self.assertFalse(correct)
        self.assertEqual(points, Decimal("4"))

    def test_matching_awards_partial_credit(self):
        question = _question(
            "matching",
            {
                "pairs": [
                    {"left": "a", "right": "1"},
                    {"left": "b", "right": "2"},
                    {"left": "c", "right": "3"},
                ]
            },
            points=6,
        )
        correct, points = grade_question(question, ["r1", "r3", "r2"])
        self.assertFalse(correct)
        self.assertEqual(points, Decimal("2"))

    def test_single_compares_option_ids_as_text(self):
        question = _question(
            "single",
            {"options": [{"text": "الف", "correct": True}, {"text": "ب"}]},
        )
        question.answer_key = {"correct_id": 1}
        self.assertTrue(grade_question(question, "1")[0])
        self.assertFalse(grade_question(question, "2")[0])

    def test_blank_answer_waits_for_review_only_when_a_human_is_needed(self):
        essay = _question("essay", {"guide": "بنویس", "min_words": 10})
        self.assertEqual(grade_question(essay, ""), (None, None))
        upload = _question("upload", {"exts": ["pdf"]})
        self.assertEqual(grade_question(upload, {}), (None, None))
        single = _question(
            "single", {"options": [{"text": "الف", "correct": True}, {"text": "ب"}]}
        )
        self.assertEqual(grade_question(single, ""), (False, Decimal("0")))


class QuestionBankTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.teacher = User.objects.create_user(
            email="bank.teacher@test.local",
            password="TestPass1404!",
            full_name="معلم بانک",
            role=User.Role.TEACHER,
        )
        cls.other_teacher = User.objects.create_user(
            email="bank.other@test.local",
            password="TestPass1404!",
            full_name="معلم دیگر",
            role=User.Role.TEACHER,
        )
        cls.student = User.objects.create_user(
            email="bank.student@test.local",
            password="TestPass1404!",
            full_name="دانشجوی بانک",
            role=User.Role.STUDENT,
        )

    def _question(self, stem="۲ + ۲ چند است؟", **overrides):
        data = {
            "id": "bank-1",
            "type": "single",
            "stem": stem,
            "topic": "حساب",
            "points": 5,
            "options": [{"text": "۴", "correct": True}, {"text": "۵"}],
            "explanation": "جمع دو عدد.",
        }
        data.update(overrides)
        return data

    def _template(self, teacher=None, **overrides):
        values = {
            "teacher": teacher or self.teacher,
            "type": "single",
            "stem": "الگوی نمونه",
            "topic": "نمونه",
            "points": 5,
            "payload": {
                "options": [
                    {"id": "o1", "text": "الف"},
                    {"id": "o2", "text": "ب"},
                ]
            },
            "answer_key": {"correct_id": "o1"},
            "explanation": "",
        }
        values.update(overrides)
        return QuestionTemplate.objects.create(**values)

    def _post(self, url, payload):
        return self.client.post(
            url, data=json.dumps(payload), content_type="application/json"
        )

    def test_bank_is_teacher_only(self):
        self.client.force_login(self.student)
        self.assertEqual(self.client.get(reverse("questions:bank")).status_code, 403)
        self.assertEqual(
            self.client.get(reverse("questions:picker")).status_code, 403
        )
        self.client.logout()
        self.assertEqual(self.client.get(reverse("questions:bank")).status_code, 302)

    def test_save_requires_a_complete_question(self):
        self.client.force_login(self.teacher)
        url = reverse("questions:template_save")
        response = self._post(url, {"question": self._question(stem="  ")})
        self.assertEqual(response.status_code, 400)
        response = self._post(
            url,
            {
                "question": self._question(
                    options=[{"text": "الف"}, {"text": "ب"}]
                )
            },
        )
        self.assertEqual(response.status_code, 400)
        self.assertFalse(QuestionTemplate.objects.exists())
        self.assertFalse(Question.objects.exists())
        self.assertFalse(Exam.objects.exists())

    def test_save_stores_payload_and_key_separately(self):
        self.client.force_login(self.teacher)
        response = self._post(
            reverse("questions:template_save"), {"question": self._question()}
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertTrue(data["ok"])
        self.assertFalse(data["updated"])
        template = QuestionTemplate.objects.get(pk=data["id"])
        self.assertEqual(template.teacher, self.teacher)
        self.assertEqual(template.answer_key, {"correct_id": "o1"})
        self.assertNotIn("correct", json.dumps(template.payload))

    def test_update_is_explicit_and_ownership_checked(self):
        self.client.force_login(self.teacher)
        template = self._template()
        response = self._post(
            reverse("questions:template_save"),
            {"template_id": template.pk, "question": self._question(stem="متن تازه")},
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["updated"])
        template.refresh_from_db()
        self.assertEqual(template.stem, "متن تازه")

        foreign = self._template(teacher=self.other_teacher)
        response = self._post(
            reverse("questions:template_save"),
            {"template_id": foreign.pk, "question": self._question()},
        )
        self.assertEqual(response.status_code, 404)

    def test_bank_search_filter_and_pagination(self):
        for index in range(25):
            self._template(
                stem=f"سؤال شماره {index}",
                topic="مبحث الف" if index % 2 else "مبحث ب",
                type="single" if index % 3 else "truefalse",
            )
        self.client.force_login(self.teacher)
        response = self.client.get(reverse("questions:bank"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context["items"]), 20)
        self.assertContains(response, "۲۵ الگوی ذخیره‌شده")

        response = self.client.get(reverse("questions:bank"), {"page": 2})
        self.assertEqual(len(response.context["items"]), 5)

        response = self.client.get(reverse("questions:bank"), {"q": "شماره 7"})
        self.assertEqual(len(response.context["items"]), 1)

        response = self.client.get(reverse("questions:bank"), {"type": "truefalse"})
        self.assertEqual(len(response.context["items"]), 9)

    def test_delete_only_own_template(self):
        self.client.force_login(self.teacher)
        template = self._template()
        foreign = self._template(teacher=self.other_teacher)
        self.assertEqual(
            self.client.post(
                reverse("questions:template_delete", args=[foreign.pk])
            ).status_code,
            404,
        )
        response = self.client.post(
            reverse("questions:template_delete", args=[template.pk])
        )
        self.assertEqual(response.status_code, 302)
        self.assertFalse(QuestionTemplate.objects.filter(pk=template.pk).exists())
        self.assertTrue(QuestionTemplate.objects.filter(pk=foreign.pk).exists())

    def test_picker_never_returns_answer_keys(self):
        self._template(stem="الگوی محرمانه")
        self.client.force_login(self.teacher)
        response = self.client.get(reverse("questions:picker"))
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["items"][0]["stem"], "الگوی محرمانه")
        body = json.dumps(data, ensure_ascii=False)
        self.assertNotIn("payload", data["items"][0])
        self.assertNotIn("answer_key", data["items"][0])
        for leak in ("correct_id", "correct_ids", "right_ids"):
            self.assertNotIn(leak, body)

    def test_import_rejects_the_whole_request_when_one_id_is_foreign(self):
        mine = self._template(stem="مال من")
        foreign = self._template(teacher=self.other_teacher, stem="مال دیگری")
        self.client.force_login(self.teacher)
        response = self._post(
            reverse("questions:template_import"), {"ids": [mine.pk, foreign.pk]}
        )
        self.assertEqual(response.status_code, 400)
        self.assertNotIn("questions", response.json())
        self.assertEqual(QuestionTemplate.objects.count(), 2)

    def test_import_limits_and_duplicate_ids(self):
        self.client.force_login(self.teacher)
        template = self._template()
        url = reverse("questions:template_import")
        self.assertEqual(self._post(url, {"ids": []}).status_code, 400)
        over = self._post(url, {"ids": list(range(1, 52))})
        self.assertEqual(over.status_code, 400)
        self.assertEqual(
            self._post(url, {"ids": [template.pk, template.pk]}).status_code, 400
        )
        self.assertEqual(self._post(url, {"ids": ["x"]}).status_code, 400)

    def test_import_returns_independent_builder_questions(self):
        template = self._template(stem="سؤال بانک", points=7)
        self.client.force_login(self.teacher)
        response = self._post(
            reverse("questions:template_import"), {"ids": [template.pk]}
        )
        self.assertEqual(response.status_code, 200)
        questions = response.json()["questions"]
        self.assertEqual(len(questions), 1)
        question = questions[0]
        self.assertEqual(question["stem"], "سؤال بانک")
        self.assertEqual(question["points"], 7)
        self.assertEqual(question["templateId"], template.pk)
        self.assertTrue(question["id"])
        self.assertNotEqual(question["id"], "bank-1")
        # Importing is a pure read: no exam, question or answer rows appear.
        self.assertFalse(Question.objects.exists())
        self.assertFalse(Exam.objects.exists())

        # Editing the template afterwards does not touch the returned copy.
        template.stem = "تغییر یافته"
        template.save()
        self.assertEqual(question["stem"], "سؤال بانک")

    def test_import_into_exam_with_attempts_is_locked(self):
        exam = Exam.objects.create(
            teacher=self.teacher,
            title="آزمون دارای تلاش",
            slug="bank-locked-exam",
            status=Exam.Status.PUBLISHED,
        )
        Attempt.objects.create(
            exam=exam,
            student=self.student,
            attempt_no=1,
            deadline_at=timezone.now(),
            max_score=10,
        )
        template = self._template()
        self.client.force_login(self.teacher)
        response = self._post(
            reverse("questions:template_import"),
            {"ids": [template.pk], "exam_id": exam.pk},
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("قفل", response.json()["error"])

    def test_import_rejects_another_teachers_exam(self):
        exam = Exam.objects.create(
            teacher=self.other_teacher,
            title="آزمون معلم دیگر",
            slug="bank-other-exam",
            status=Exam.Status.DRAFT,
        )
        template = self._template()
        self.client.force_login(self.teacher)
        response = self._post(
            reverse("questions:template_import"),
            {"ids": [template.pk], "exam_id": exam.pk},
        )
        self.assertEqual(response.status_code, 404)
