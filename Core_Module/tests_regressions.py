"""Regression guards for the benchmark-driven fixes (see FIXES_REPORT.md).

Each test pins one of the problems found in BENCHMARK_REPORT.md so a later
change cannot silently bring it back.
"""

import re
from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.db import connection
from django.test import SimpleTestCase, TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from Accounts_Module.models import User
from Attempts_Module.models import Answer, Attempt
from Exams_Module.models import Exam
from Questions_Module.models import Question
from Questions_Module.payloads import build_payload

CSS_DIR = Path(settings.BASE_DIR) / "static" / "css"
PASSWORD = "TestPass1404!"


def make_teacher(email="teacher@reg.local", name="معلم"):
    return User.objects.create_user(
        email=email, password=PASSWORD, full_name=name, role=User.Role.TEACHER
    )


def make_student(email="student@reg.local", name="دانشجو"):
    return User.objects.create_user(
        email=email, password=PASSWORD, full_name=name, role=User.Role.STUDENT
    )


def make_exam(teacher, slug, title="آزمون", **kwargs):
    defaults = {
        "teacher": teacher,
        "slug": slug,
        "title": title,
        "subject": Exam.Subject.MATH,
        "level": Exam.Level.INTERMEDIATE,
        "duration_minutes": 30,
        "attempts_allowed": 0,
        "status": Exam.Status.PUBLISHED,
    }
    defaults.update(kwargs)
    return Exam.objects.create(**defaults)


def make_single_question(exam, client_id="q1", position=1, points=5):
    payload, key = build_payload(
        {
            "type": "single",
            "options": [{"text": "درست", "correct": True}, {"text": "نادرست"}],
        }
    )
    return Question.objects.create(
        exam=exam,
        client_id=client_id,
        type="single",
        stem="گزینه‌ی درست کدام است؟",
        points=points,
        position=position,
        payload=payload,
        answer_key=key,
    )


def make_attempt(
    exam, student, status=Attempt.Status.SUBMITTED, attempt_no=1, needs_review=False
):
    now = timezone.now()
    return Attempt.objects.create(
        exam=exam,
        student=student,
        attempt_no=attempt_no,
        status=status,
        deadline_at=now + timedelta(minutes=30),
        submitted_at=now if status != Attempt.Status.IN_PROGRESS else None,
        needs_review=needs_review,
    )


class TemplateStaticPrefixRegressionTests(TestCase):
    """P0-1: `{% static '' %}` used to crash every page under Manifest storage."""

    def test_base_html_declares_static_prefix_and_inlines_theme_init(self):
        response = self.client.get(reverse("core:home"))
        self.assertEqual(response.status_code, 200)
        # JS resolves runtime assets through <html data-static="…">.
        self.assertContains(response, f'data-static="{settings.STATIC_URL}"')
        # theme-init is inlined so it is not a render-blocking request any more.
        self.assertContains(response, "ario-theme")
        self.assertNotContains(response, "js/theme-init.js")


class HomeViewPerformanceTests(TestCase):
    """P2-5: home page aggregates instead of per-card queries."""

    @classmethod
    def setUpTestData(cls):
        cls.teacher = make_teacher()
        cls.s1 = make_student("s1@reg.local")
        cls.s2 = make_student("s2@reg.local")
        cls.exams = [
            make_exam(cls.teacher, f"home-{index}", title=f"آزمون {index}")
            for index in range(3)
        ]
        make_attempt(cls.exams[0], cls.s1)
        make_attempt(cls.exams[0], cls.s2)
        make_attempt(cls.exams[1], cls.s1)
        # One in-progress attempt must not count towards "completed attempts".
        make_attempt(cls.exams[2], cls.s1, status=Attempt.Status.IN_PROGRESS)

    def test_stats_match_database(self):
        response = self.client.get(reverse("core:home"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.context["stats"],
            {"students": 2, "teachers": 1, "exams": 3, "attempts": 3},
        )

    def test_featured_exams_are_pre_annotated(self):
        response = self.client.get(reverse("core:home"))
        featured = list(response.context["featured_exams"])
        self.assertEqual(len(featured), 3)
        for exam in featured:
            self.assertTrue(hasattr(exam, "stat_participants"))
            self.assertTrue(hasattr(exam, "stat_questions"))

    def test_home_query_count_stays_bounded(self):
        with CaptureQueriesContext(connection) as queries:
            response = self.client.get(reverse("core:home"))
        self.assertEqual(response.status_code, 200)
        # Was 11 queries before the fix; 6 leaves room for session/auth lookups.
        self.assertLessEqual(len(queries), 6, [q["sql"][:120] for q in queries])


class CatalogPopularSortTests(TestCase):
    """P1-1: `?sort=popular` must order by attempt count without a slow join."""

    @classmethod
    def setUpTestData(cls):
        cls.teacher = make_teacher()
        cls.students = [make_student(f"pop{i}@reg.local") for i in range(3)]
        cls.popular = make_exam(cls.teacher, "pop-a", title="پرخواهان")
        cls.middle = make_exam(cls.teacher, "pop-b", title="میانه")
        cls.fresh = make_exam(cls.teacher, "pop-c", title="بدون شرکت‌کننده")
        for student in cls.students:
            make_attempt(cls.popular, student)
        make_attempt(cls.middle, cls.students[0])

    def test_popular_orders_by_attempt_count(self):
        response = self.client.get(reverse("exams:list"), {"sort": "popular"})
        self.assertEqual(response.status_code, 200)
        exams = list(response.context["exams"])
        self.assertEqual(
            [exam.slug for exam in exams], ["pop-a", "pop-b", "pop-c"]
        )
        self.assertEqual([exam.participants for exam in exams], [3, 1, 0])


class ExamManageStreamingStatsTests(TestCase):
    """P0-4: manage page computes stats in SQL and only loads review/AI rows."""

    @classmethod
    def setUpTestData(cls):
        cls.teacher = make_teacher("manage@reg.local")
        cls.student_a = make_student("ma@reg.local", "دانشجوی الف")
        cls.student_b = make_student("mb@reg.local", "دانشجوی ب")
        cls.exam = make_exam(cls.teacher, "manage-stats", title="آزمون مدیریت")
        cls.q1 = make_single_question(cls.exam, "m1", 1)
        cls.q2 = make_single_question(cls.exam, "m2", 2)

        cls.attempt_a = make_attempt(cls.exam, cls.student_a, Attempt.Status.GRADED)
        Answer.objects.create(
            attempt=cls.attempt_a,
            question=cls.q1,
            response={"choice": 0},
            is_correct=True,
            awarded_points=5,
            graded_by=Answer.GradedBy.AUTO,
        )
        Answer.objects.create(
            attempt=cls.attempt_a,
            question=cls.q2,
            response={"choice": 1},
            is_correct=False,
            awarded_points=0,
            graded_by=Answer.GradedBy.AUTO,
        )

        # Student B: q1 is a pending uploaded file, q2 was graded by the AI.
        cls.attempt_b = make_attempt(
            cls.exam, cls.student_b, Attempt.Status.SUBMITTED, needs_review=True
        )
        Answer.objects.create(
            attempt=cls.attempt_b,
            question=cls.q1,
            response={},
            file="uploads/answers/scan.pdf",
            file_name="scan.pdf",
            is_correct=None,
        )
        Answer.objects.create(
            attempt=cls.attempt_b,
            question=cls.q2,
            response={"choice": 0},
            is_correct=True,
            awarded_points=5,
            graded_by=Answer.GradedBy.AI,
            ai_confidence=40,
        )

    def test_rows_question_stats_review_and_ai_panels(self):
        self.client.force_login(self.teacher)
        response = self.client.get(
            reverse("exams:manage", kwargs={"slug": self.exam.slug})
        )
        self.assertEqual(response.status_code, 200)
        rows = {row["attempt"].pk: row for row in response.context["row_items"]}
        self.assertEqual(rows[self.attempt_a.pk]["answered"], 2)
        # The empty response still counts as answered because a file was uploaded.
        self.assertEqual(rows[self.attempt_b.pk]["answered"], 2)
        self.assertTrue(rows[self.attempt_b.pk]["pending"])

        stats = {row["question"].pk: row for row in response.context["question_rows"]}
        self.assertEqual(
            (stats[self.q1.pk]["answered"], stats[self.q1.pk]["correct"], stats[self.q1.pk]["pending"]),
            (2, 1, 1),
        )
        self.assertEqual(
            (stats[self.q2.pk]["answered"], stats[self.q2.pk]["correct"], stats[self.q2.pk]["pending"]),
            (2, 1, 0),
        )

        self.assertEqual(response.context["review_total"], 1)
        review = response.context["review_preview"][0]
        self.assertEqual(review["answer"].pk, self.attempt_b.answers.get(question=self.q1).pk)
        self.assertFalse(review["blank"])

        self.assertEqual(response.context["ai_graded_total"], 1)
        ai_row = list(response.context["ai_graded_items"])[0]
        self.assertTrue(ai_row["low"])
        self.assertEqual(ai_row["answer"].question_id, self.q2.pk)


class TakeExamReadPathTests(TestCase):
    """P1-2 / P2-6: resuming an attempt is a pure read and loads answers once."""

    @classmethod
    def setUpTestData(cls):
        cls.teacher = make_teacher("take@reg.local")
        cls.student = make_student("take-student@reg.local")
        cls.exam = make_exam(cls.teacher, "take-read", title="آزمون خواندن")
        cls.q1 = make_single_question(cls.exam, "t1", 1)
        cls.q2 = make_single_question(cls.exam, "t2", 2)

    def test_first_visit_starts_and_resume_renders(self):
        self.client.force_login(self.student)
        url = reverse("attempts:take", kwargs={"slug": self.exam.slug})
        first = self.client.get(url)
        self.assertEqual(first.status_code, 200)
        attempt = Attempt.objects.get(exam=self.exam, student=self.student)

        with CaptureQueriesContext(connection) as queries:
            second = self.client.get(url)
        self.assertEqual(second.status_code, 200)
        sqls = [query["sql"] for query in queries]

        answer_selects = [
            sql
            for sql in sqls
            if "Attempts_Module_answer" in sql
            and sql.lstrip().upper().startswith("SELECT")
        ]
        # Answers used to be queried three times (dict, initial state, template).
        self.assertEqual(len(answer_selects), 1, answer_selects)

        writes = [
            sql
            for sql in sqls
            if sql.lstrip().upper().startswith(("INSERT", "UPDATE", "DELETE"))
        ]
        if connection.vendor == "postgresql":
            # PostgreSQL takes a row lock on resume; it must not write anything.
            self.assertEqual(writes, [], writes)
            self.assertEqual(
                Attempt.objects.filter(exam=self.exam, student=self.student).count(), 1
            )
        self.assertEqual(attempt.status, Attempt.Status.IN_PROGRESS)


class CssRegressionGuardTests(SimpleTestCase):
    """P1-5 / P1-8 / P1-9: layout, contrast and legibility guards."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.sheets = {
            path.name: path.read_text(encoding="utf-8")
            for path in CSS_DIR.glob("*.css")
            if path.name != "print.css"
        }

    def test_no_screen_font_size_below_12px(self):
        pattern = re.compile(r"font-size\s*:\s*([0-9.]+)(px|rem|em)\b")
        offenders = []
        for name, text in self.sheets.items():
            for match in pattern.finditer(text):
                value = float(match.group(1))
                px = value * 16 if match.group(2) in ("rem", "em") else value
                if px < 12:
                    offenders.append((name, match.group(0)))
        self.assertEqual(offenders, [])

    def test_low_contrast_opacity_hacks_are_gone(self):
        self.assertNotIn("opacity: .82", self.sheets["base.css"])
        self.assertNotIn("badge-card.is-locked { opacity", self.sheets["app.css"])
        self.assertNotIn("opacity: .85", self.sheets["studio.css"])

    def test_runner_topbar_compacts_on_narrow_phones(self):
        runner = self.sheets["runner.css"]
        self.assertIn("@media (max-width: 420px)", runner)
        self.assertIn(".runner-topbar .brand { display: none; }", runner)

    def test_theme_toggle_sizing_is_shared_not_shell_only(self):
        self.assertIn(".theme-toggle {", self.sheets["components.css"])
        self.assertNotIn(".theme-toggle {", self.sheets["shell.css"])
        self.assertRegex(
            self.sheets["components.css"],
            r"\.theme-toggle\s*\{[^}]*width:\s*44px;[^}]*height:\s*44px;",
        )

    def test_checkboxes_meet_minimum_hit_area(self):
        self.assertRegex(
            self.sheets["components.css"],
            r"\.check input\[type=\"checkbox\"\][^{]*\{[^}]*width:\s*24px;[^}]*height:\s*24px;",
        )
