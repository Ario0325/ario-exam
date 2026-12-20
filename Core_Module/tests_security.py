"""Regression tests for the security audit fixes.

Each class pins one finding: CSV formula injection, upload extension
whitelisting, rate limits on short codes and password resets, malformed-JSON
robustness and the production secret-key guard.
"""

import json
import os
import secrets
import subprocess
import sys
from datetime import timedelta

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from Accounts_Module.models import LoginAttempt, User
from Attempts_Module.models import Answer, Attempt, PracticeSession
from Attempts_Module.services import save_answers, start_attempt
from Classes_Module.models import Classroom, Membership
from Exams_Module.models import Exam
from Exams_Module.views_teacher.exam_manage import _csv_safe
from Questions_Module.models import Question
from Questions_Module.payloads import build_payload


def single_payload():
    return build_payload(
        {
            "type": "single",
            "options": [{"text": "درست", "correct": True}, {"text": "نادرست"}],
        }
    )


def make_question(exam, client_id="q1", position=1, **overrides):
    payload, answer_key = overrides.pop("built", single_payload())
    fields = {
        "exam": exam,
        "client_id": client_id,
        "type": "single",
        "stem": "سؤال آزمایشی",
        "points": 5,
        "position": position,
        "payload": payload,
        "answer_key": answer_key,
    }
    fields.update(overrides)
    return Question.objects.create(**fields)


def make_exam(teacher, slug, **overrides):
    fields = {
        "teacher": teacher,
        "slug": slug,
        "title": f"آزمون {slug}",
        "subject": Exam.Subject.MATH,
        "level": Exam.Level.INTERMEDIATE,
        "duration_minutes": 30,
        "attempts_allowed": 0,
        "status": Exam.Status.PUBLISHED,
    }
    fields.update(overrides)
    return Exam.objects.create(**fields)


class SecurityTestBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.teacher = User.objects.create_user(
            email="sec.teacher@test.local",
            password="TestPass1404!",
            full_name="معلم امنیتی",
            role=User.Role.TEACHER,
        )
        cls.student = User.objects.create_user(
            email="sec.student@test.local",
            password="TestPass1404!",
            full_name="دانشجوی امنیتی",
            role=User.Role.STUDENT,
        )

    def post_json(self, url, payload):
        return self.client.post(
            url, data=json.dumps(payload), content_type="application/json"
        )


class CsvExportSecurityTests(SecurityTestBase):
    def test_formula_in_display_name_is_neutralised(self):
        evil = User.objects.create_user(
            email="csv.evil@test.local",
            password="TestPass1404!",
            full_name='=HYPERLINK("http://evil.example","click")',
            role=User.Role.STUDENT,
        )
        exam = make_exam(self.teacher, "csv-export")
        now = timezone.now()
        Attempt.objects.create(
            exam=exam,
            student=evil,
            attempt_no=1,
            deadline_at=now + timedelta(minutes=30),
            status=Attempt.Status.GRADED,
            score=5,
            max_score=5,
            submitted_at=now,
        )
        self.client.force_login(self.teacher)
        response = self.client.get(reverse("exams:results_csv", args=[exam.slug]))
        text = response.content.decode("utf-8-sig")
        self.assertIn("'=HYPERLINK", text)
        self.assertNotIn('"=HYPERLINK', text)
        self.assertNotIn(",=HYPERLINK", text)

    def test_csv_safe_prefixes_every_formula_character(self):
        for raw in ("=1+1", "+SUM(A1)", "-2+3", "@cmd", "\t=1", "\r=1"):
            self.assertEqual(_csv_safe(raw), "'" + raw)
        self.assertEqual(_csv_safe("سارا رضایی"), "سارا رضایی")
        self.assertEqual(_csv_safe(None), "")
        self.assertEqual(_csv_safe(12), "12")


class UploadWhitelistTests(SecurityTestBase):
    def test_payload_rejects_active_extensions(self):
        for ext in ("html", "htm", "svg", "js", "php", "exe", "bat", "sh"):
            with self.subTest(ext=ext):
                with self.assertRaises(ValidationError):
                    build_payload({"type": "upload", "exts": [ext]})

    def test_payload_normalises_and_clamps_upload_settings(self):
        payload, _ = build_payload(
            {"type": "upload", "exts": [".PDF", "jpg", "pdf"], "maxSize": 999}
        )
        self.assertEqual(payload["exts"], ["pdf", "jpg"])
        self.assertEqual(payload["max_size_mb"], 20)

    def test_runtime_rejects_extension_outside_whitelist_even_for_old_rows(self):
        exam = make_exam(self.teacher, "upload-old-row")
        question = make_question(
            exam,
            type="upload",
            built=({"exts": ["html"], "max_size_mb": 1}, {}),
            stem="فایل بفرست.",
        )
        attempt = start_attempt(self.student, exam)
        self.client.force_login(self.student)
        response = self.client.post(
            reverse("attempts:autosave", args=[attempt.pk]),
            {
                "question_id": question.pk,
                "file": SimpleUploadedFile("x.html", b"<script>alert(1)</script>"),
            },
        )
        self.assertEqual(response.status_code, 400)
        self.assertFalse(Answer.objects.filter(attempt=attempt, file__gt="").exists())

    def test_runtime_rejects_svg_when_question_payload_lists_it(self):
        exam = make_exam(self.teacher, "upload-svg-row")
        question = make_question(
            exam,
            type="upload",
            built=({"exts": ["svg"], "max_size_mb": 1}, {}),
            stem="فایل بفرست.",
        )
        attempt = start_attempt(self.student, exam)
        self.client.force_login(self.student)
        response = self.client.post(
            reverse("attempts:autosave", args=[attempt.pk]),
            {
                "question_id": question.pk,
                "file": SimpleUploadedFile("x.svg", b"<svg onload=alert(1)>"),
            },
        )
        self.assertEqual(response.status_code, 400)


class GateThrottleTests(SecurityTestBase):
    def setUp(self):
        self.exam = make_exam(
            self.teacher,
            "gate-throttle",
            is_private=True,
            access_code="AB12CD",
        )
        make_question(self.exam)
        self.url = reverse("exams:gate", args=[self.exam.slug])

    def test_wrong_codes_are_rate_limited(self):
        for _ in range(5):
            response = self.client.post(self.url, {"code": "WRONG1"})
            self.assertEqual(response.status_code, 200)
        blocked = self.client.post(self.url, {"code": "AB12CD"})
        self.assertEqual(blocked.status_code, 429)
        self.assertNotIn(f"exam_access_{self.exam.pk}", self.client.session)
        self.assertEqual(
            LoginAttempt.objects.filter(email=f"gate:{self.exam.pk}").count(), 5
        )

    def test_limit_is_per_exam(self):
        for _ in range(5):
            self.client.post(self.url, {"code": "WRONG1"})
        other = make_exam(
            self.teacher,
            "gate-other",
            is_private=True,
            access_code="XY34ZW",
        )
        response = self.client.post(
            reverse("exams:gate", args=[other.slug]), {"code": "XY34ZW"}
        )
        self.assertEqual(response.status_code, 302)

    def test_correct_code_resets_failures(self):
        for _ in range(4):
            self.client.post(self.url, {"code": "WRONG1"})
        ok = self.client.post(self.url, {"code": "AB12CD"})
        self.assertEqual(ok.status_code, 302)
        self.assertFalse(
            LoginAttempt.objects.filter(email=f"gate:{self.exam.pk}").exists()
        )


class ClassJoinThrottleTests(SecurityTestBase):
    def test_join_codes_are_rate_limited(self):
        classroom = Classroom.objects.create(teacher=self.teacher, name="کلاس امنیتی")
        self.client.force_login(self.student)
        url = reverse("classes:join")
        for _ in range(5):
            response = self.client.post(url, {"code": "NOPE99"})
            self.assertEqual(response.status_code, 200)
        blocked = self.client.post(url, {"code": classroom.code})
        self.assertContains(blocked, "تلاش‌های ناموفق")
        self.assertFalse(
            Membership.objects.filter(classroom=classroom, student=self.student).exists()
        )

    def test_valid_code_still_joins_before_the_limit(self):
        classroom = Classroom.objects.create(teacher=self.teacher, name="کلاس باز")
        self.client.force_login(self.student)
        response = self.client.post(reverse("classes:join"), {"code": classroom.code})
        self.assertEqual(response.status_code, 302)
        self.assertTrue(
            Membership.objects.filter(classroom=classroom, student=self.student).exists()
        )


class PasswordResetThrottleTests(SecurityTestBase):
    def test_reset_requests_are_throttled_for_known_addresses_too(self):
        url = reverse("accounts:password_reset")
        for _ in range(5):
            response = self.client.post(url, {"email": self.student.email})
            self.assertEqual(response.status_code, 302)
        self.assertEqual(
            LoginAttempt.objects.filter(email=f"reset:{self.student.email}").count(), 5
        )
        blocked = self.client.post(url, {"email": self.student.email})
        self.assertEqual(blocked.status_code, 302)
        self.assertEqual(
            LoginAttempt.objects.filter(email=f"reset:{self.student.email}").count(), 5
        )

    def test_reset_timeout_is_short(self):
        self.assertEqual(settings.PASSWORD_RESET_TIMEOUT, 3600)


class MalformedPayloadTests(SecurityTestBase):
    def setUp(self):
        self.exam = make_exam(self.teacher, "malformed-json")
        self.question = make_question(self.exam)
        self.attempt = start_attempt(self.student, self.exam)
        self.client.force_login(self.student)
        self.autosave_url = reverse("attempts:autosave", args=[self.attempt.pk])

    def test_autosave_rejects_non_object_payloads(self):
        for payload in ([1, 2], "text", 5, None):
            with self.subTest(payload=payload):
                response = self.post_json(self.autosave_url, payload)
                self.assertEqual(response.status_code, 400)

    def test_autosave_rejects_wrongly_typed_answers_and_flags(self):
        self.assertEqual(
            self.post_json(self.autosave_url, {"answers": [1, 2]}).status_code, 400
        )
        self.assertEqual(
            self.post_json(self.autosave_url, {"flags": "x"}).status_code, 400
        )
        ok = self.post_json(
            self.autosave_url,
            {"answers": {str(self.question.pk): "o1"}, "flags": {str(self.question.pk): True}},
        )
        self.assertEqual(ok.status_code, 200)
        self.assertTrue(ok.json()["ok"])

    def test_service_rejects_non_dict_answers(self):
        with self.assertRaises(ValidationError):
            save_answers(self.attempt, ["bad"])
        with self.assertRaises(ValidationError):
            save_answers(self.attempt, {}, flags=["bad"])

    def test_upload_with_invalid_question_id_is_a_400(self):
        response = self.client.post(self.autosave_url, {"question_id": "abc"})
        self.assertEqual(response.status_code, 400)

    def test_integrity_endpoint_rejects_non_object_payload(self):
        exam = make_exam(self.teacher, "integrity-json", integrity_monitor=True)
        make_question(exam)
        attempt = start_attempt(self.student, exam)
        response = self.post_json(reverse("attempts:integrity", args=[attempt.pk]), [1])
        self.assertEqual(response.status_code, 400)

    def test_practice_check_rejects_non_object_payload(self):
        session = PracticeSession.objects.create(
            student=self.student, exam=self.exam, question_ids=[self.question.pk]
        )
        response = self.post_json(
            reverse("attempts:practice_check", args=[session.pk]), ["x"]
        )
        self.assertEqual(response.status_code, 400)


class TeacherInputRobustnessTests(SecurityTestBase):
    def setUp(self):
        self.exam = make_exam(self.teacher, "robust-exam")
        make_question(self.exam)
        self.client.force_login(self.teacher)

    def test_draft_save_rejects_malformed_shapes(self):
        url = reverse("exams:draft_save")
        self.assertEqual(self.post_json(url, ["x"]).status_code, 400)
        self.assertEqual(
            self.post_json(url, {"exam_id": "abc", "revision": 0}).status_code, 400
        )
        self.assertEqual(
            self.post_json(
                url,
                {"exam_id": self.exam.pk, "revision": self.exam.revision, "settings": ["x"]},
            ).status_code,
            400,
        )

    def test_draft_save_tolerates_wrong_question_field_types(self):
        response = self.post_json(
            reverse("exams:draft_save"),
            {
                "exam_id": self.exam.pk,
                "revision": self.exam.revision,
                "title": 123,
                "settings": {"description": ["not", "text"]},
                "questions": [
                    {
                        "id": "client-1",
                        "type": "short",
                        "stem": 123,
                        "topic": 45,
                        "points": "abc",
                        "accepts": ["پاسخ"],
                        "max_length": "abc",
                        "explanation": {"x": 1},
                    }
                ],
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["ok"])

    def test_template_save_tolerates_untrusted_field_types(self):
        url = reverse("questions:template_save")
        ok = self.post_json(
            url,
            {
                "question": {
                    "type": "single",
                    "stem": "سؤال با امتیاز نامعتبر",
                    "points": "abc",
                    "options": [{"text": "الف", "correct": True}, {"text": "ب"}],
                }
            },
        )
        self.assertEqual(ok.status_code, 200)
        bad = self.post_json(
            url,
            {
                "question": {
                    "type": "short",
                    "stem": "سؤال کوتاه",
                    "accepts": ["x"],
                    "max_length": "abc",
                }
            },
        )
        self.assertEqual(bad.status_code, 400)
        non_text_stem = self.post_json(
            url,
            {
                "question": {
                    "type": "single",
                    "stem": 123,
                    "options": [{"text": "الف", "correct": True}, {"text": "ب"}],
                }
            },
        )
        self.assertEqual(non_text_stem.status_code, 400)

    def test_payload_validation_rejects_non_finite_numbers_and_bad_types(self):
        with self.assertRaises(ValidationError):
            build_payload({"type": "numeric", "value": "nan"})
        with self.assertRaises(ValidationError):
            build_payload({"type": "numeric", "value": "1", "tolerance": "inf"})
        with self.assertRaises(ValidationError):
            build_payload({"type": "short", "accepts": ["x"], "max_length": "abc"})
        with self.assertRaises(ValidationError):
            build_payload(
                {
                    "type": "single",
                    "options": [{"text": 123, "correct": True}, {"text": "ب"}],
                }
            )
        payload, _ = build_payload(
            {"type": "short", "accepts": ["x"], "max_length": "99999"}
        )
        self.assertEqual(payload["max_length"], 2000)

    def test_manual_grade_rejects_non_finite_points(self):
        essay_payload, essay_key = build_payload({"type": "essay", "guide": "x"})
        essay = make_question(
            self.exam,
            client_id="essay-1",
            position=2,
            type="essay",
            built=(essay_payload, essay_key),
        )
        now = timezone.now()
        attempt = Attempt.objects.create(
            exam=self.exam,
            student=self.student,
            attempt_no=1,
            deadline_at=now + timedelta(minutes=30),
            status=Attempt.Status.SUBMITTED,
            needs_review=True,
            score=0,
            max_score=5,
            submitted_at=now,
        )
        answer = Answer.objects.create(
            attempt=attempt, question=essay, response="متن پاسخ"
        )
        url = reverse("exams:manual_grade", args=[answer.pk])
        for bad in ("nan", "inf", "-inf", "abc"):
            with self.subTest(bad=bad):
                response = self.client.post(url, {"points": bad})
                self.assertEqual(response.status_code, 302)
                answer.refresh_from_db()
                self.assertIsNone(answer.awarded_points)
        self.client.post(url, {"points": "4", "feedback": "خوب"})
        answer.refresh_from_db()
        self.assertEqual(float(answer.awarded_points), 4.0)

    def test_class_assign_with_invalid_exam_id_redirects(self):
        classroom = Classroom.objects.create(teacher=self.teacher, name="کلاس مقاوم")
        response = self.client.post(
            reverse("classes:assign_exam", args=[classroom.pk]), {"exam": "abc"}
        )
        self.assertEqual(response.status_code, 302)
        self.assertFalse(classroom.exams.exists())


class ProdSettingsGuardTests(TestCase):
    @staticmethod
    def _import_prod(secret_key):
        env = os.environ.copy()
        env["DJANGO_SECRET_KEY"] = secret_key
        env["DJANGO_ALLOWED_HOSTS"] = "example.test"
        return subprocess.run(
            [sys.executable, "-c", "import config.settings.prod"],
            cwd=str(settings.BASE_DIR),
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )

    def test_prod_rejects_placeholder_and_short_secret_keys(self):
        for key in ("dev-only-change-me-ario-exam", "short-key", "django-insecure-abc"):
            with self.subTest(key=key):
                result = self._import_prod(key)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("ImproperlyConfigured", result.stderr)

    def test_prod_accepts_a_long_random_secret_key(self):
        result = self._import_prod(secrets.token_urlsafe(48))
        self.assertEqual(result.returncode, 0, result.stderr)
