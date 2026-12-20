import json

from django.test import TestCase
from django.urls import reverse

from Accounts_Module.models import User
from Exams_Module.models import Exam
from Questions_Module.models import Question
from Questions_Module.payloads import build_payload

from .achievements import evaluate_achievements
from .models import Attempt, Certificate, IntegrityEvent, PracticeSession
from .services import manual_grade, save_answers, start_attempt, submit_attempt


def make_single(exam, position=1, points=5, stem="گزینه‌ی درست کدام است؟"):
    payload, key = build_payload(
        {
            "type": "single",
            "options": [{"text": "درست", "correct": True}, {"text": "نادرست"}],
        }
    )
    return Question.objects.create(
        exam=exam,
        client_id=f"s{position}",
        type="single",
        stem=stem,
        points=points,
        position=position,
        payload=payload,
        answer_key=key,
    )


def make_essay(exam, position=2, points=5):
    payload, key = build_payload(
        {"type": "essay", "guide": "توضیح بده", "min_words": 0}
    )
    return Question.objects.create(
        exam=exam,
        client_id=f"e{position}",
        type="essay",
        stem="پاسخ تشریحی بنویس.",
        points=points,
        position=position,
        payload=payload,
        answer_key=key,
    )


class FeatureTestBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.teacher = User.objects.create_user(
            email="feat.teacher@test.local",
            password="TestPass1404!",
            full_name="معلم قابلیت‌ها",
            role=User.Role.TEACHER,
        )
        cls.student = User.objects.create_user(
            email="feat.student@test.local",
            password="TestPass1404!",
            full_name="دانشجوی قابلیت‌ها",
            role=User.Role.STUDENT,
        )
        cls.other = User.objects.create_user(
            email="feat.other@test.local",
            password="TestPass1404!",
            full_name="دانشجوی دیگر",
            role=User.Role.STUDENT,
        )
        cls.exam = Exam.objects.create(
            teacher=cls.teacher,
            slug="feature-exam",
            title="آزمون قابلیت‌ها",
            subject=Exam.Subject.MATH,
            level=Exam.Level.INTERMEDIATE,
            duration_minutes=30,
            attempts_allowed=0,
            status=Exam.Status.PUBLISHED,
            pass_percent=50,
        )
        cls.q1 = make_single(cls.exam, 1, 5)
        cls.q2 = make_single(cls.exam, 2, 5, stem="سؤال دوم")


class NegativeMarkingAndPassTests(FeatureTestBase):
    def test_wrong_penalty_reduces_score_and_never_goes_negative(self):
        self.exam.wrong_penalty = 20
        self.exam.save(update_fields=["wrong_penalty"])
        attempt = start_attempt(self.student, self.exam)
        save_answers(attempt, {self.q1.pk: "o1", self.q2.pk: "o2"})
        attempt = submit_attempt(attempt)
        # 5 correct, 5 - 20% of 5 = -1 for the wrong one
        self.assertEqual(float(attempt.score), 4.0)
        wrong = attempt.answers.get(question=self.q2)
        self.assertEqual(float(wrong.awarded_points), -1.0)
        self.assertEqual(attempt.status, Attempt.Status.GRADED)

    def test_penalty_does_not_apply_to_blank_answers(self):
        self.exam.wrong_penalty = 50
        self.exam.save(update_fields=["wrong_penalty"])
        attempt = start_attempt(self.student, self.exam)
        save_answers(attempt, {self.q1.pk: "o1"})
        attempt = submit_attempt(attempt)
        self.assertEqual(float(attempt.score), 5.0)
        self.assertEqual(attempt.answers.count(), 1)

    def test_score_is_floored_at_zero_when_all_wrong(self):
        self.exam.wrong_penalty = 100
        self.exam.save(update_fields=["wrong_penalty"])
        attempt = start_attempt(self.student, self.exam)
        save_answers(attempt, {self.q1.pk: "o2", self.q2.pk: "o2"})
        attempt = submit_attempt(attempt)
        self.assertEqual(float(attempt.score), 0.0)
        self.assertFalse(attempt.passed)

    def test_passed_uses_the_exam_threshold(self):
        self.exam.pass_percent = 60
        self.exam.save(update_fields=["pass_percent"])
        attempt = start_attempt(self.student, self.exam)
        save_answers(attempt, {self.q1.pk: "o1", self.q2.pk: "o2"})
        attempt = submit_attempt(attempt)
        self.assertEqual(attempt.percentage, 50.0)
        self.assertFalse(attempt.passed)
        self.exam.pass_percent = 50
        self.exam.save(update_fields=["pass_percent"])
        attempt.exam = self.exam
        self.assertTrue(attempt.passed)
        self.assertEqual(self.exam.pass_score_20, 10.0)

    def test_exam_pass_score_20_follows_percent(self):
        self.exam.pass_percent = 70
        self.exam.save(update_fields=["pass_percent"])
        self.assertEqual(self.exam.pass_score_20, 14.0)


class CertificateTests(FeatureTestBase):
    def _passed_attempt(self, student=None):
        attempt = start_attempt(student or self.student, self.exam)
        save_answers(attempt, {self.q1.pk: "o1", self.q2.pk: "o1"})
        return submit_attempt(attempt)

    def _failed_attempt(self):
        attempt = start_attempt(self.other, self.exam)
        save_answers(attempt, {self.q1.pk: "o2"})
        return submit_attempt(attempt)

    def test_certificate_is_issued_for_passed_attempt_and_can_be_verified(self):
        attempt = self._passed_attempt()
        self.client.force_login(self.student)
        response = self.client.get(reverse("attempts:certificate", args=[attempt.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "attempts/certificate.html")
        certificate = Certificate.objects.get(attempt=attempt)
        self.assertEqual(certificate.student, self.student)
        self.assertEqual(certificate.exam, self.exam)
        self.assertEqual(len(certificate.code), 10)
        self.assertContains(response, certificate.code)

        self.client.logout()
        verify = self.client.get(
            reverse("attempts:verify_code", args=[certificate.code.lower()])
        )
        self.assertEqual(verify.status_code, 200)
        self.assertContains(verify, "گواهی معتبر است")
        self.assertContains(verify, self.student.full_name)
        self.assertContains(verify, self.exam.title)

    def test_certificate_is_not_issued_for_failed_attempt(self):
        attempt = self._failed_attempt()
        self.client.force_login(self.other)
        response = self.client.get(reverse("attempts:certificate", args=[attempt.pk]))
        self.assertEqual(response.status_code, 302)
        self.assertFalse(Certificate.objects.filter(attempt=attempt).exists())

    def test_certificate_endpoint_is_only_for_the_owner_or_teacher(self):
        attempt = self._passed_attempt()
        self.client.force_login(self.other)
        response = self.client.get(reverse("attempts:certificate", args=[attempt.pk]))
        self.assertEqual(response.status_code, 403)

    def test_verification_page_reports_unknown_code(self):
        response = self.client.get(reverse("attempts:verify_code", args=["ZZZZZZZZZZ"]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "پیدا نشد")
        form = self.client.get(reverse("attempts:verify"))
        self.assertEqual(form.status_code, 200)
        self.assertContains(form, "استعلام")

    def test_regrade_below_threshold_revokes_certificate(self):
        attempt = self._passed_attempt()
        self.client.force_login(self.student)
        self.client.get(reverse("attempts:certificate", args=[attempt.pk]))
        self.assertTrue(Certificate.objects.filter(attempt=attempt).exists())
        answer = attempt.answers.get(question=self.q1)
        manual_grade(answer, 0, "بازبینی")
        other_answer = attempt.answers.get(question=self.q2)
        manual_grade(other_answer, 0, "بازبینی")
        attempt.refresh_from_db()
        self.assertFalse(attempt.passed)
        self.assertFalse(Certificate.objects.filter(attempt=attempt).exists())


class ReportCardTests(FeatureTestBase):
    def test_report_card_renders_for_owner_and_teacher(self):
        attempt = start_attempt(self.student, self.exam)
        save_answers(attempt, {self.q1.pk: "o1", self.q2.pk: "o2"})
        attempt = submit_attempt(attempt)
        url = reverse("attempts:report", args=[attempt.pk])

        self.client.force_login(self.student)
        owner = self.client.get(url)
        self.assertEqual(owner.status_code, 200)
        self.assertTemplateUsed(owner, "attempts/report_card.html")
        self.assertContains(owner, self.exam.title)
        self.assertContains(owner, self.student.full_name)

        self.client.force_login(self.teacher)
        teacher = self.client.get(url)
        self.assertEqual(teacher.status_code, 200)

        self.client.force_login(self.other)
        stranger = self.client.get(url)
        self.assertEqual(stranger.status_code, 403)

    def test_result_page_links_to_report_and_marks_failure(self):
        attempt = start_attempt(self.student, self.exam)
        save_answers(attempt, {self.q1.pk: "o2"})
        attempt = submit_attempt(attempt)
        self.client.force_login(self.student)
        response = self.client.get(reverse("attempts:result", args=[attempt.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, reverse("attempts:report", args=[attempt.pk]))
        self.assertContains(response, "نیاز به تلاش بیشتر")
        self.assertFalse(response.context["passed"])
        self.assertFalse(response.context["can_get_certificate"])


class PracticeTests(FeatureTestBase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.essay = make_essay(cls.exam, 3, 5)

    def _finished_attempt(self, wrong=True, show_answers=True):
        self.exam.show_answers = show_answers
        self.exam.save(update_fields=["show_answers"])
        attempt = start_attempt(self.student, self.exam)
        save_answers(
            attempt,
            {
                self.q1.pk: "o1",
                self.q2.pk: "o2" if wrong else "o1",
                self.essay.pk: "پاسخ من",
            },
        )
        attempt = submit_attempt(attempt)
        manual_grade(attempt.answers.get(question=self.essay), 5, "خوب")
        attempt.refresh_from_db()
        return attempt

    def test_start_creates_session_with_only_missed_auto_graded_questions(self):
        attempt = self._finished_attempt()
        self.client.force_login(self.student)
        response = self.client.post(reverse("attempts:practice_start", args=[attempt.pk]))
        session = PracticeSession.objects.get(student=self.student)
        self.assertRedirects(response, reverse("attempts:practice", args=[session.pk]))
        self.assertEqual(session.question_ids, [self.q2.pk])
        self.assertEqual(session.source_attempt_id, attempt.pk)

    def test_check_endpoint_gives_instant_feedback_without_touching_attempt(self):
        attempt = self._finished_attempt()
        session = PracticeSession.objects.create(
            student=self.student,
            exam=self.exam,
            source_attempt=attempt,
            question_ids=[self.q2.pk],
        )
        before_attempts = Attempt.objects.count()
        before_score = attempt.score
        self.client.force_login(self.student)

        page = self.client.get(reverse("attempts:practice", args=[session.pk]))
        self.assertEqual(page.status_code, 200)
        self.assertTemplateUsed(page, "attempts/practice.html")
        self.assertContains(page, self.q2.stem)

        url = reverse("attempts:practice_check", args=[session.pk])
        first = self.client.post(
            url,
            data=json.dumps({"question_id": self.q2.pk, "response": "o2"}),
            content_type="application/json",
        )
        self.assertEqual(first.status_code, 200)
        data = first.json()
        self.assertTrue(data["ok"])
        self.assertFalse(data["correct"])
        self.assertTrue(data["correct_text"])
        self.assertTrue(data["complete"])
        self.assertEqual(data["answered_count"], 1)

        # Re-checking the same question is idempotent and keeps the first verdict.
        again = self.client.post(
            url,
            data=json.dumps({"question_id": self.q2.pk, "response": "o1"}),
            content_type="application/json",
        )
        self.assertFalse(again.json()["correct"])

        session.refresh_from_db()
        self.assertEqual(session.answered_count, 1)
        self.assertEqual(session.correct_count, 0)
        self.assertIsNotNone(session.completed_at)
        self.assertEqual(Attempt.objects.count(), before_attempts)
        attempt.refresh_from_db()
        self.assertEqual(attempt.score, before_score)

    def test_correct_practice_answer_is_reported(self):
        attempt = self._finished_attempt()
        session = PracticeSession.objects.create(
            student=self.student,
            exam=self.exam,
            source_attempt=attempt,
            question_ids=[self.q2.pk],
        )
        self.client.force_login(self.student)
        response = self.client.post(
            reverse("attempts:practice_check", args=[session.pk]),
            data=json.dumps({"question_id": self.q2.pk, "response": "o1"}),
            content_type="application/json",
        )
        self.assertTrue(response.json()["correct"])
        self.assertEqual(response.json()["correct_count"], 1)

    def test_practice_is_blocked_when_answers_are_hidden(self):
        attempt = self._finished_attempt(show_answers=False)
        self.client.force_login(self.student)
        response = self.client.post(reverse("attempts:practice_start", args=[attempt.pk]))
        self.assertRedirects(response, reverse("attempts:result", args=[attempt.pk]))
        self.assertFalse(PracticeSession.objects.exists())

    def test_no_mistakes_means_no_session(self):
        attempt = self._finished_attempt(wrong=False)
        self.client.force_login(self.student)
        response = self.client.post(reverse("attempts:practice_start", args=[attempt.pk]))
        self.assertRedirects(response, reverse("attempts:result", args=[attempt.pk]))
        self.assertFalse(PracticeSession.objects.exists())

    def test_other_student_cannot_open_or_check_the_session(self):
        attempt = self._finished_attempt()
        session = PracticeSession.objects.create(
            student=self.student,
            exam=self.exam,
            source_attempt=attempt,
            question_ids=[self.q2.pk],
        )
        self.client.force_login(self.other)
        page = self.client.get(reverse("attempts:practice", args=[session.pk]))
        self.assertEqual(page.status_code, 404)
        check = self.client.post(
            reverse("attempts:practice_check", args=[session.pk]),
            data=json.dumps({"question_id": self.q2.pk, "response": "o1"}),
            content_type="application/json",
        )
        self.assertEqual(check.status_code, 404)

    def test_check_rejects_questions_outside_the_session(self):
        attempt = self._finished_attempt()
        session = PracticeSession.objects.create(
            student=self.student,
            exam=self.exam,
            source_attempt=attempt,
            question_ids=[self.q2.pk],
        )
        self.client.force_login(self.student)
        response = self.client.post(
            reverse("attempts:practice_check", args=[session.pk]),
            data=json.dumps({"question_id": self.q1.pk, "response": "o1"}),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 400)


class AchievementTests(FeatureTestBase):
    def test_badges_are_computed_from_finished_attempts(self):
        empty = evaluate_achievements([])
        self.assertEqual(empty["earned"], 0)
        self.assertEqual(empty["total"], 8)
        self.assertFalse(any(item["earned"] for item in empty["items"]))

        attempt = start_attempt(self.student, self.exam)
        save_answers(attempt, {self.q1.pk: "o1", self.q2.pk: "o1"})
        finished = submit_attempt(attempt)
        result = evaluate_achievements([finished])
        by_key = {item["key"]: item for item in result["items"]}
        self.assertTrue(by_key["first_exam"]["earned"])
        self.assertTrue(by_key["passer"]["earned"])
        self.assertTrue(by_key["perfect"]["earned"])
        self.assertFalse(by_key["ten_exams"]["earned"])
        self.assertEqual(by_key["ten_exams"]["current"], 1)
        self.assertIsNotNone(by_key["first_exam"]["earned_at"])

    def test_dashboard_shows_badges_section(self):
        attempt = start_attempt(self.student, self.exam)
        save_answers(attempt, {self.q1.pk: "o1"})
        submit_attempt(attempt)
        self.client.force_login(self.student)
        response = self.client.get(reverse("attempts:student_dashboard"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "نشان‌ها و دستاوردها")
        self.assertEqual(response.context["achievements"]["total"], 8)
        self.assertGreaterEqual(response.context["achievements"]["earned"], 1)


class IntegrityTests(FeatureTestBase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.exam.integrity_monitor = True
        cls.exam.save(update_fields=["integrity_monitor"])

    def _post(self, attempt, kind):
        return self.client.post(
            reverse("attempts:integrity", args=[attempt.pk]),
            data=json.dumps({"kind": kind}),
            content_type="application/json",
        )

    def test_events_are_recorded_and_debounced(self):
        attempt = start_attempt(self.student, self.exam)
        self.client.force_login(self.student)
        first = self._post(attempt, "tab_hidden")
        self.assertEqual(first.status_code, 200)
        self.assertEqual(first.json()["total"], 1)
        duplicate = self._post(attempt, "tab_hidden")
        self.assertEqual(duplicate.json()["total"], 1)
        copy = self._post(attempt, "copy")
        self.assertEqual(copy.json()["total"], 2)
        self.assertEqual(
            IntegrityEvent.objects.filter(attempt=attempt).count(), 2
        )

    def test_invalid_kind_and_wrong_student_are_rejected(self):
        attempt = start_attempt(self.student, self.exam)
        self.client.force_login(self.student)
        bad = self._post(attempt, "self_destruct")
        self.assertEqual(bad.status_code, 400)
        self.client.force_login(self.other)
        foreign = self._post(attempt, "copy")
        self.assertEqual(foreign.status_code, 404)
        self.assertEqual(IntegrityEvent.objects.count(), 0)

    def test_disabled_monitor_ignores_events(self):
        self.exam.integrity_monitor = False
        self.exam.save(update_fields=["integrity_monitor"])
        attempt = start_attempt(self.student, self.exam)
        self.client.force_login(self.student)
        response = self._post(attempt, "copy")
        self.assertEqual(response.status_code, 400)
        self.assertFalse(IntegrityEvent.objects.exists())

    def test_finished_attempt_ignores_events(self):
        attempt = start_attempt(self.student, self.exam)
        save_answers(attempt, {self.q1.pk: "o1"})
        submit_attempt(attempt)
        self.client.force_login(self.student)
        response = self._post(attempt, "copy")
        self.assertEqual(response.status_code, 400)

    def test_runner_exposes_integrity_endpoint_and_teacher_sees_warnings(self):
        attempt = start_attempt(self.student, self.exam)
        self.client.force_login(self.student)
        page = self.client.get(reverse("attempts:take", args=[self.exam.slug]))
        self.assertEqual(page.status_code, 200)
        self.assertEqual(
            page.context["integrity_url"],
            reverse("attempts:integrity", args=[attempt.pk]),
        )
        self.assertContains(page, "پایش یکپارچگی")

        self.client.force_login(self.student)
        self._post(attempt, "tab_hidden")
        save_answers(attempt, {self.q1.pk: "o1"})
        submit_attempt(attempt)

        self.client.force_login(self.teacher)
        manage = self.client.get(reverse("exams:manage", args=[self.exam.slug]))
        self.assertEqual(manage.status_code, 200)
        self.assertEqual(manage.context["integrity_total"], 1)
        self.assertContains(manage, "رویداد یکپارچگی")
