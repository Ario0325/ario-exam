import io
import json
from datetime import timedelta

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from Accounts_Module.models import User
from Exams_Module.models import Exam
from Notifications_Module.models import Notification
from Questions_Module.models import Question
from Questions_Module.payloads import build_payload

from . import views
from .models import Answer, Attempt
from .services import (
    manual_grade,
    save_answers,
    start_attempt,
    submit_attempt,
)
from .views import _upload_limit


class AttemptFlowTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.teacher = User.objects.create_user(
            email="teacher@test.local",
            password="TestPass1404!",
            full_name="معلم آزمایشی",
            role=User.Role.TEACHER,
        )
        cls.student = User.objects.create_user(
            email="student@test.local",
            password="TestPass1404!",
            full_name="دانشجوی آزمایشی",
            role=User.Role.STUDENT,
        )
        cls.other = User.objects.create_user(
            email="other@test.local",
            password="TestPass1404!",
            full_name="دانشجوی دیگر",
            role=User.Role.STUDENT,
        )
        cls.exam = Exam.objects.create(
            teacher=cls.teacher,
            slug="attempt-flow",
            title="آزمون جریان تلاش",
            subject=Exam.Subject.MATH,
            level=Exam.Level.INTERMEDIATE,
            duration_minutes=30,
            attempts_allowed=0,
            status=Exam.Status.PUBLISHED,
        )
        single_payload, single_key = build_payload(
            {
                "type": "single",
                "options": [
                    {"text": "درست", "correct": True},
                    {"text": "نادرست"},
                ],
            }
        )
        cls.single = Question.objects.create(
            exam=cls.exam,
            client_id="q1",
            type="single",
            stem="گزینه‌ی درست کدام است؟",
            points=5,
            position=1,
            payload=single_payload,
            answer_key=single_key,
        )
        essay_payload, essay_key = build_payload(
            {"type": "essay", "guide": "توضیح بده", "min_words": 10}
        )
        cls.essay = Question.objects.create(
            exam=cls.exam,
            client_id="q2",
            type="essay",
            stem="توضیح بده.",
            points=5,
            position=2,
            payload=essay_payload,
            answer_key=essay_key,
        )

    def test_start_attempt_sets_server_deadline(self):
        attempt = start_attempt(self.student, self.exam)
        self.assertEqual(attempt.status, Attempt.Status.IN_PROGRESS)
        self.assertGreater(attempt.deadline_at, timezone.now())
        self.assertEqual(attempt.max_score, 10)

    def test_start_attempt_reuses_the_single_active_attempt(self):
        first = start_attempt(self.student, self.exam)
        second = start_attempt(self.student, self.exam)
        self.assertEqual(first.pk, second.pk)
        self.assertEqual(
            Attempt.objects.filter(exam=self.exam, student=self.student).count(), 1
        )
        self.assertEqual(
            Notification.objects.filter(
                recipient=self.teacher, kind=Notification.Kind.EXAM
            ).count(),
            1,
        )

    def test_database_rejects_a_second_active_attempt(self):
        first = start_attempt(self.student, self.exam)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Attempt.objects.create(
                exam=self.exam,
                student=self.student,
                attempt_no=first.attempt_no + 1,
                deadline_at=first.deadline_at,
                max_score=first.max_score,
            )

    def test_save_and_submit_grades_and_marks_manual(self):
        attempt = start_attempt(self.student, self.exam)
        save_answers(
            attempt,
            {
                self.single.pk: "o1",
                self.essay.pk: "پاسخ تشریحی من",
            },
        )
        attempt = submit_attempt(attempt)
        self.assertEqual(attempt.score, 5)
        self.assertTrue(attempt.needs_review)
        self.assertEqual(attempt.status, Attempt.Status.SUBMITTED)
        self.assertTrue(
            Notification.objects.filter(recipient=self.student, kind="result").exists()
        )
        self.assertTrue(
            Notification.objects.filter(recipient=self.teacher, kind="exam").exists()
        )

    def test_autosave_endpoint_persists_answers(self):
        attempt = start_attempt(self.student, self.exam)
        self.client.force_login(self.student)
        response = self.client.post(
            reverse("attempts:autosave", args=[attempt.pk]),
            data=json.dumps({"answers": {str(self.single.pk): "o2"}}),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["ok"])
        self.assertEqual(
            Answer.objects.get(attempt=attempt, question=self.single).response, "o2"
        )

    def test_submit_endpoint_returns_result_url(self):
        attempt = start_attempt(self.student, self.exam)
        save_answers(attempt, {self.single.pk: "o1"})
        self.client.force_login(self.student)
        response = self.client.post(reverse("attempts:submit", args=[attempt.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json()["result_url"],
            reverse("attempts:result", args=[attempt.pk]),
        )

    def test_expired_attempt_rejects_autosave_and_submit(self):
        attempt = start_attempt(self.student, self.exam)
        Attempt.objects.filter(pk=attempt.pk).update(
            deadline_at=timezone.now() - timedelta(minutes=5)
        )
        attempt.refresh_from_db()
        self.client.force_login(self.student)
        response = self.client.post(
            reverse("attempts:autosave", args=[attempt.pk]),
            data={str(self.single.pk): "o1"},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 400)
        attempt.refresh_from_db()
        self.assertEqual(attempt.status, Attempt.Status.EXPIRED)
        response = self.client.post(reverse("attempts:submit", args=[attempt.pk]))
        self.assertEqual(response.status_code, 400)

    def test_stale_autosave_cannot_change_a_submitted_answer(self):
        attempt = start_attempt(self.student, self.exam)
        save_answers(attempt, {self.single.pk: "o1"})
        stale = Attempt.objects.get(pk=attempt.pk)
        submit_attempt(attempt)

        with self.assertRaises(ValidationError):
            save_answers(stale, {self.single.pk: "o2"})

        answer = Answer.objects.get(attempt=attempt, question=self.single)
        self.assertEqual(answer.response, "o1")
        self.assertEqual(answer.awarded_points, 5)

    def test_stale_submit_preserves_manual_grade_and_notifications(self):
        attempt = start_attempt(self.student, self.exam)
        save_answers(attempt, {self.single.pk: "o1", self.essay.pk: "پاسخ"})
        stale = Attempt.objects.get(pk=attempt.pk)
        submit_attempt(attempt)
        answer = Answer.objects.get(attempt=attempt, question=self.essay)
        manual_grade(answer, 4, "بازخورد")
        notice_count = Notification.objects.count()

        result = submit_attempt(stale)

        answer.refresh_from_db()
        self.assertEqual(result.status, Attempt.Status.GRADED)
        self.assertEqual(result.score, 9)
        self.assertEqual(answer.awarded_points, 4)
        self.assertEqual(answer.feedback, "بازخورد")
        self.assertEqual(Notification.objects.count(), notice_count)

    def test_direct_expired_submit_persists_expiry_without_grading(self):
        attempt = start_attempt(self.student, self.exam)
        save_answers(attempt, {self.single.pk: "o1"})
        Attempt.objects.filter(pk=attempt.pk).update(
            deadline_at=timezone.now() - timedelta(seconds=1)
        )
        attempt.refresh_from_db()
        notice_count = Notification.objects.count()

        with self.assertRaises(ValidationError):
            submit_attempt(attempt)

        attempt.refresh_from_db()
        self.assertEqual(attempt.status, Attempt.Status.EXPIRED)
        self.assertIsNotNone(attempt.submitted_at)
        self.assertEqual(attempt.score, 0)
        self.assertIsNone(attempt.answers.get(question=self.single).awarded_points)
        self.assertEqual(Notification.objects.count(), notice_count)

    def test_manual_grading_rejects_an_unsubmitted_attempt(self):
        attempt = start_attempt(self.student, self.exam)
        save_answers(attempt, {self.essay.pk: "هنوز در حال نوشتن"})
        answer = attempt.answers.get(question=self.essay)
        notice_count = Notification.objects.count()

        with self.assertRaises(ValidationError):
            manual_grade(answer, 4)

        attempt.refresh_from_db()
        answer.refresh_from_db()
        self.assertEqual(attempt.status, Attempt.Status.IN_PROGRESS)
        self.assertIsNone(answer.awarded_points)
        self.assertEqual(Notification.objects.count(), notice_count)

    def test_teacher_cannot_grade_an_answer_before_submission(self):
        attempt = start_attempt(self.student, self.exam)
        save_answers(attempt, {self.essay.pk: "پاسخ در حال نوشتن"})
        answer = attempt.answers.get(question=self.essay)
        self.client.force_login(self.teacher)

        response = self.client.post(
            reverse("exams:manual_grade", args=[answer.pk]),
            {"points": 4, "feedback": "زودهنگام"},
        )

        self.assertRedirects(response, reverse("exams:manage", args=[self.exam.slug]))
        answer.refresh_from_db()
        attempt.refresh_from_db()
        self.assertIsNone(answer.awarded_points)
        self.assertEqual(answer.feedback, "")
        self.assertEqual(attempt.status, Attempt.Status.IN_PROGRESS)

    def test_attempt_limit_enforced(self):
        self.exam.attempts_allowed = 1
        self.exam.save(update_fields=["attempts_allowed"])
        attempt = start_attempt(self.student, self.exam)
        submit_attempt(attempt)
        with self.assertRaises(ValidationError):
            start_attempt(self.student, self.exam)

    def test_detail_offers_resume_when_the_start_quota_is_used(self):
        self.exam.attempts_allowed = 1
        self.exam.save(update_fields=["attempts_allowed"])
        attempt = start_attempt(self.student, self.exam)
        self.client.force_login(self.student)
        url = reverse("exams:detail", args=[self.exam.slug])

        response = self.client.get(url)

        self.assertContains(response, "ادامهٔ آزمون")
        self.assertNotContains(response, "تلاش‌های شما تکمیل شده")
        self.assertEqual(response.context["active_attempt"].pk, attempt.pk)
        resumed = self.client.get(reverse("attempts:take", args=[self.exam.slug]))
        self.assertEqual(resumed.status_code, 200)
        self.assertEqual(resumed.context["attempt"].pk, attempt.pk)
        self.assertEqual(Attempt.objects.filter(exam=self.exam, student=self.student).count(), 1)

    def test_detail_does_not_offer_resume_for_expired_or_foreign_attempts(self):
        self.exam.attempts_allowed = 1
        self.exam.save(update_fields=["attempts_allowed"])
        attempt = start_attempt(self.student, self.exam)
        start_attempt(self.other, self.exam)
        Attempt.objects.filter(pk=attempt.pk).update(
            deadline_at=timezone.now() - timedelta(seconds=1)
        )
        self.client.force_login(self.student)

        response = self.client.get(reverse("exams:detail", args=[self.exam.slug]))

        self.assertIsNone(response.context["active_attempt"])
        self.assertContains(response, "تلاش‌های شما تکمیل شده")
        self.assertNotContains(response, "ادامهٔ آزمون")

    def test_student_cannot_open_other_result(self):
        attempt = start_attempt(self.student, self.exam)
        submit_attempt(attempt)
        self.client.force_login(self.other)
        response = self.client.get(reverse("attempts:result", args=[attempt.pk]))
        self.assertEqual(response.status_code, 403)

    def test_teacher_can_open_student_result(self):
        attempt = start_attempt(self.student, self.exam)
        submit_attempt(attempt)
        self.client.force_login(self.teacher)
        response = self.client.get(reverse("attempts:result", args=[attempt.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "بازگشت به مدیریت آزمون")

    def test_teacher_cannot_take_exam(self):
        self.client.force_login(self.teacher)
        response = self.client.get(reverse("attempts:take", args=[self.exam.slug]))
        self.assertEqual(response.status_code, 403)

    def test_no_student_page_carries_an_answer_marker(self):
        """The key must never travel to the browser, not even under another name."""
        self.client.force_login(self.student)
        attempt = start_attempt(self.student, self.exam)
        urls = [reverse("attempts:take", args=[self.exam.slug])]
        save_answers(attempt, {self.single.pk: "o1"})
        submit_attempt(attempt)
        urls += [
            reverse("exams:list"),
            reverse("exams:detail", args=[self.exam.slug]),
            reverse("attempts:student_dashboard"),
            reverse("attempts:my_results"),
            reverse("attempts:result", args=[attempt.pk]),
            reverse("notifications:list"),
        ]
        for url in urls:
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200)
                html = response.content.decode("utf-8")
                for marker in ("answer_key", "correct_id", "correct_ids", "right_ids"):
                    self.assertNotIn(marker, html)

    def test_student_sees_only_own_attempts(self):
        attempt = start_attempt(self.student, self.exam)
        submit_attempt(attempt)
        other_attempt = start_attempt(self.other, self.exam)
        submit_attempt(other_attempt)
        self.client.force_login(self.student)
        response = self.client.get(reverse("attempts:my_results"))
        self.assertContains(response, self.exam.title)
        self.assertEqual(response.context["stats"]["count"], 1)
        self.assertEqual(response.context["page_obj"].paginator.count, 1)

    def test_results_history_paginates_and_filters_on_the_server(self):
        url = reverse("attempts:my_results")
        for _ in range(12):
            submit_attempt(start_attempt(self.student, self.exam))
        self.client.force_login(self.student)

        first_page = self.client.get(url)
        self.assertEqual(first_page.context["page_obj"].paginator.count, 12)
        self.assertEqual(len(first_page.context["page_obj"].object_list), 10)
        second_page = self.client.get(f"{url}?page=2")
        self.assertEqual(len(second_page.context["page_obj"].object_list), 2)

        great = self.client.get(url, {"band": "great"})
        self.assertEqual(great.context["results_count"], 0)
        low = self.client.get(url, {"band": "low"})
        self.assertEqual(low.context["results_count"], 12)

        found = self.client.get(url, {"q": self.exam.title[:6]})
        self.assertEqual(found.context["results_count"], 12)
        missing = self.client.get(url, {"q": "ناشناخته"})
        self.assertEqual(missing.context["results_count"], 0)
        self.assertContains(missing, "نتیجه‌ای پیدا نشد")

    def test_require_all_blocks_submit_until_every_question_is_answered(self):
        self.exam.require_all = True
        self.exam.save(update_fields=["require_all"])
        attempt = start_attempt(self.student, self.exam)
        save_answers(attempt, {self.single.pk: "o1"})

        with self.assertRaises(ValidationError) as caught:
            submit_attempt(attempt)
        self.assertIn("همه‌ی سؤال‌ها", caught.exception.messages[0])
        attempt.refresh_from_db()
        self.assertEqual(attempt.status, Attempt.Status.IN_PROGRESS)
        self.assertIsNone(attempt.submitted_at)

        save_answers(attempt, {self.essay.pk: "پاسخ کامل"})
        attempt = submit_attempt(attempt)
        self.assertEqual(attempt.status, Attempt.Status.SUBMITTED)

    def test_require_all_counts_a_file_upload_as_answered(self):
        upload_exam = Exam.objects.create(
            teacher=self.teacher,
            slug="require-all-upload",
            title="آزمون الزامی با فایل",
            duration_minutes=30,
            attempts_allowed=0,
            status=Exam.Status.PUBLISHED,
            require_all=True,
        )
        payload, answer_key = build_payload({"type": "upload", "exts": ["png"]})
        question = Question.objects.create(
            exam=upload_exam,
            client_id="u1",
            type="upload",
            stem="فایل بفرست.",
            points=5,
            position=1,
            payload=payload,
            answer_key=answer_key,
        )
        attempt = start_attempt(self.student, upload_exam)
        self.client.force_login(self.student)
        self.client.post(
            reverse("attempts:autosave", args=[attempt.pk]),
            {
                "question_id": question.pk,
                "file": SimpleUploadedFile("answer.png", self._png_bytes(), "image/png"),
            },
        )
        attempt = submit_attempt(attempt)
        self.assertEqual(attempt.status, Attempt.Status.SUBMITTED)

    def test_max_score_stays_frozen_after_the_teacher_edits_points(self):
        attempt = start_attempt(self.student, self.exam)
        Question.objects.filter(pk=self.essay.pk).update(points=20)
        save_answers(attempt, {self.single.pk: "o1", self.essay.pk: "توضیح"})
        attempt = submit_attempt(attempt)
        self.assertEqual(attempt.max_score, 10)
        self.assertEqual(attempt.score, 5)
        self.assertEqual(attempt.percentage, 50.0)

    def test_blank_essay_reaches_the_review_queue(self):
        attempt = start_attempt(self.student, self.exam)
        save_answers(attempt, {self.single.pk: "o1"})
        attempt = submit_attempt(attempt)
        self.assertTrue(attempt.needs_review)
        self.assertEqual(attempt.status, Attempt.Status.SUBMITTED)
        blank = Answer.objects.get(attempt=attempt, question=self.essay)
        self.assertIsNone(blank.awarded_points)
        self.assertIsNone(blank.is_correct)

    def test_grading_the_last_pending_answer_finishes_the_attempt(self):
        attempt = start_attempt(self.student, self.exam)
        save_answers(attempt, {self.single.pk: "o1"})
        attempt = submit_attempt(attempt)
        blank = Answer.objects.get(attempt=attempt, question=self.essay)
        attempt = manual_grade(blank, 4, "خوب بود")
        self.assertFalse(attempt.needs_review)
        self.assertEqual(attempt.status, Attempt.Status.GRADED)
        self.assertEqual(attempt.score, 9)

    def test_manual_grade_notifies_the_student(self):
        attempt = start_attempt(self.student, self.exam)
        save_answers(attempt, {self.single.pk: "o1"})
        attempt = submit_attempt(attempt)
        blank = Answer.objects.get(attempt=attempt, question=self.essay)
        before = Notification.objects.filter(recipient=self.student).count()
        manual_grade(blank, 2, "دقیق‌تر بنویس")
        note = Notification.objects.get(
            recipient=self.student, title="نمره‌ی دستی آزمون ثبت شد"
        )
        self.assertEqual(note.kind, Notification.Kind.RESULT)
        self.assertEqual(note.url, reverse("attempts:result", args=[attempt.pk]))
        self.assertIn("دقیق‌تر بنویس", note.body)
        self.assertEqual(
            Notification.objects.filter(recipient=self.student).count(), before + 1
        )

    def test_attempt_numbering_survives_a_gap_in_the_sequence(self):
        for number in (1, 3):
            Attempt.objects.create(
                exam=self.exam,
                student=self.student,
                attempt_no=number,
                deadline_at=timezone.now() + timedelta(minutes=30),
                max_score=10,
                status=Attempt.Status.GRADED,
            )
        attempt = start_attempt(self.student, self.exam)
        self.assertEqual(attempt.attempt_no, 4)

    @staticmethod
    def _png_bytes():
        from PIL import Image

        buffer = io.BytesIO()
        Image.new("RGB", (4, 4), "white").save(buffer, format="PNG")
        return buffer.getvalue()


class AnswerUploadSecurityTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.teacher = User.objects.create_user(
            email="upload.teacher@test.local",
            password="TestPass1404!",
            full_name="معلم بارگذاری",
            role=User.Role.TEACHER,
        )
        cls.student = User.objects.create_user(
            email="upload.student@test.local",
            password="TestPass1404!",
            full_name="دانشجوی بارگذاری",
        )
        cls.other = User.objects.create_user(
            email="upload.other@test.local",
            password="TestPass1404!",
            full_name="دانشجوی دیگر",
        )
        cls.exam = Exam.objects.create(
            teacher=cls.teacher,
            slug="upload-security",
            title="آزمون بارگذاری فایل",
            duration_minutes=30,
            attempts_allowed=0,
            status=Exam.Status.PUBLISHED,
        )
        payload, answer_key = build_payload(
            {"type": "upload", "exts": ["png"], "maxSize": 1}
        )
        cls.question = Question.objects.create(
            exam=cls.exam,
            client_id="u1",
            type="upload",
            stem="فایل پاسخ را بارگذاری کن.",
            points=5,
            position=1,
            payload=payload,
            answer_key=answer_key,
        )

    def _png(self):
        from PIL import Image

        buffer = io.BytesIO()
        Image.new("RGB", (4, 4), "white").save(buffer, format="PNG")
        return buffer.getvalue()

    def _upload(self, user, name, content):
        attempt = start_attempt(user, self.exam)
        self.client.force_login(user)
        response = self.client.post(
            reverse("attempts:autosave", args=[attempt.pk]),
            {"question_id": self.question.pk, "file": SimpleUploadedFile(name, content, "image/png")},
        )
        return attempt, response

    def test_valid_image_is_stored_under_an_unguessable_name(self):
        attempt, response = self._upload(self.student, "secret name.png", self._png())
        self.assertEqual(response.status_code, 200)
        answer = Answer.objects.get(attempt=attempt, question=self.question)
        self.assertNotIn("secret", answer.file.name)
        self.assertTrue(answer.file.name.startswith(f"uploads/attempts/{attempt.pk}/"))
        self.assertEqual(answer.file_name, "secret name.png")

    def test_upload_after_deadline_preserves_the_previous_file(self):
        attempt, response = self._upload(self.student, "original.png", self._png())
        self.assertEqual(response.status_code, 200)
        answer = Answer.objects.get(attempt=attempt, question=self.question)
        original_path = answer.file.name
        Attempt.objects.filter(pk=attempt.pk).update(
            deadline_at=timezone.now() - timedelta(seconds=1)
        )

        response = self.client.post(
            reverse("attempts:autosave", args=[attempt.pk]),
            {"question_id": self.question.pk,
             "file": SimpleUploadedFile("late.png", self._png(), "image/png")},
        )

        self.assertEqual(response.status_code, 400)
        attempt.refresh_from_db()
        self.assertEqual(attempt.status, Attempt.Status.EXPIRED)
        self.assertIsNotNone(attempt.submitted_at)
        answer.refresh_from_db()
        self.assertEqual(answer.file.name, original_path)
        self.assertEqual(answer.file_name, "original.png")
        self.assertEqual(answer.response, {"name": "original.png"})

    def test_upload_cannot_replace_a_submitted_or_graded_answer(self):
        for grade in (False, True):
            with self.subTest(graded=grade):
                attempt, response = self._upload(self.student, "original.png", self._png())
                self.assertEqual(response.status_code, 200)
                attempt = submit_attempt(attempt)
                answer = Answer.objects.get(attempt=attempt, question=self.question)
                if grade:
                    attempt = manual_grade(answer, 4, "بازخورد معلم")
                original_path = answer.file.name
                original_score = attempt.score
                original_status = attempt.status
                original_points = answer.awarded_points
                notices = Notification.objects.count()

                response = self.client.post(
                    reverse("attempts:autosave", args=[attempt.pk]),
                    {"question_id": self.question.pk,
                     "file": SimpleUploadedFile("replacement.png", self._png(), "image/png")},
                )

                self.assertEqual(response.status_code, 400)
                answer.refresh_from_db()
                attempt.refresh_from_db()
                self.assertEqual(answer.file.name, original_path)
                self.assertEqual(answer.response, {"name": "original.png"})
                self.assertEqual(answer.awarded_points, original_points)
                self.assertEqual(attempt.score, original_score)
                self.assertEqual(attempt.status, original_status)
                self.assertEqual(Notification.objects.count(), notices)

    def test_oversize_upload_is_rejected(self):
        _, response = self._upload(self.student, "big.png", b"x" * (1024 * 1024 + 10))
        self.assertEqual(response.status_code, 400)
        self.assertIn("حجم فایل", response.json()["error"])

    def test_disguised_non_image_is_rejected(self):
        _, response = self._upload(self.student, "shell.png", b"#!/bin/sh\nrm -rf /\n")
        self.assertEqual(response.status_code, 400)
        self.assertIn("تصویر", response.json()["error"])

    def test_server_caps_a_tampered_size_claim(self):
        self.question.payload["max_size_mb"] = 9999
        self.assertEqual(_upload_limit(self.question), views.MAX_UPLOAD_MB * 1024 * 1024)

    def test_only_owner_and_exam_teacher_may_download(self):
        attempt, response = self._upload(self.student, "answer.png", self._png())
        self.assertEqual(response.status_code, 200)
        answer = Answer.objects.get(attempt=attempt, question=self.question)
        url = reverse("attempts:file", args=[attempt.pk, answer.pk])

        self.client.force_login(self.student)
        owned = self.client.get(url)
        self.assertEqual(owned.status_code, 200)
        self.assertIn("attachment", owned["Content-Disposition"])

        self.client.force_login(self.other)
        self.assertEqual(self.client.get(url).status_code, 403)

        self.client.force_login(self.teacher)
        self.assertEqual(self.client.get(url).status_code, 200)

        self.client.logout()
        anonymous = self.client.get(url)
        self.assertEqual(anonymous.status_code, 302)
        self.assertIn(reverse("accounts:login"), anonymous.url)

    def test_raw_media_path_is_not_routable(self):
        attempt, response = self._upload(self.student, "answer.png", self._png())
        answer = Answer.objects.get(attempt=attempt, question=self.question)
        self.client.logout()
        raw = self.client.get(f"/media/{answer.file.name}")
        self.assertIn(raw.status_code, (403, 404))


class ResultBreakdownTests(TestCase):
    """Type/topic breakdowns must label pending answers, not count them wrong."""

    @classmethod
    def setUpTestData(cls):
        cls.teacher = User.objects.create_user(
            email="breakdown-teacher@test.local",
            password="TestPass1404!",
            full_name="معلم تحلیل",
            role=User.Role.TEACHER,
        )
        cls.student = User.objects.create_user(
            email="breakdown-student@test.local",
            password="TestPass1404!",
            full_name="دانشجوی تحلیل",
            role=User.Role.STUDENT,
        )
        cls.exam = Exam.objects.create(
            teacher=cls.teacher,
            slug="result-breakdown",
            title="آزمون تحلیل",
            subject=Exam.Subject.MATH,
            level=Exam.Level.INTERMEDIATE,
            duration_minutes=30,
            status=Exam.Status.PUBLISHED,
        )
        single_payload, single_key = build_payload(
            {"type": "single", "options": [{"text": "درست", "correct": True}, {"text": "غلط"}]}
        )
        cls.single = Question.objects.create(
            exam=cls.exam, client_id="b1", type="single", stem="سؤال مشتق",
            topic="مشتق", points=2, position=1,
            payload=single_payload, answer_key=single_key,
        )
        essay_payload, essay_key = build_payload({"type": "essay", "min_words": 5})
        cls.essay = Question.objects.create(
            exam=cls.exam, client_id="b2", type="essay", stem="توضیح مشتق",
            topic="مشتق", points=3, position=2,
            payload=essay_payload, answer_key=essay_key,
        )
        numeric_payload, numeric_key = build_payload(
            {"type": "numeric", "value": "5", "tolerance": "0.1"}
        )
        cls.numeric = Question.objects.create(
            exam=cls.exam, client_id="b3", type="numeric", stem="حاصل انتگرال",
            topic="انتگرال", points=2, position=3,
            payload=numeric_payload, answer_key=numeric_key,
        )

    def _attempt(self):
        attempt = start_attempt(self.student, self.exam)
        save_answers(
            attempt,
            {
                self.single.pk: "o1",
                self.essay.pk: "مشتق نرخ تغییر است.",
                self.numeric.pk: "7",
            },
        )
        attempt = submit_attempt(attempt)
        self.client.force_login(self.student)
        return attempt

    def test_type_stats_exclude_pending_from_the_percentage(self):
        attempt = self._attempt()
        response = self.client.get(reverse("attempts:result", args=[attempt.pk]))
        self.assertEqual(response.status_code, 200)
        rows = {row["label"]: row for row in response.context["type_stats"]}

        self.assertEqual(rows["تک‌گزینه‌ای"]["percent"], 100)
        self.assertEqual(rows["تک‌گزینه‌ای"]["pending"], 0)
        self.assertEqual(rows["تشریحی"]["graded"], 0)
        self.assertEqual(rows["تشریحی"]["pending"], 1)
        self.assertEqual(rows["تشریحی"]["percent"], 0)
        self.assertEqual(rows["عددی"]["percent"], 0)

    def test_topic_stats_group_by_topic_and_put_weakest_first(self):
        attempt = self._attempt()
        response = self.client.get(reverse("attempts:result", args=[attempt.pk]))
        rows = response.context["topic_stats"]
        by_label = {row["label"]: row for row in rows}

        self.assertEqual(by_label["مشتق"]["count"], 2)
        self.assertEqual(by_label["مشتق"]["correct"], 1)
        self.assertEqual(by_label["مشتق"]["pending"], 1)
        self.assertEqual(by_label["مشتق"]["percent"], 100)
        self.assertEqual(by_label["انتگرال"]["percent"], 0)
        self.assertEqual(rows[0]["label"], "انتگرال")

    def test_result_page_shows_the_topic_breakdown_and_pending_note(self):
        attempt = self._attempt()
        response = self.client.get(reverse("attempts:result", args=[attempt.pk]))
        self.assertContains(response, "عملکرد به تفکیک مبحث")
        self.assertContains(response, "پاسخ در انتظار بازبینی")
        self.assertContains(response, "مشتق")
        self.assertContains(response, "انتگرال")

    def test_results_list_marks_a_provisional_attempt(self):
        self._attempt()
        response = self.client.get(reverse("attempts:my_results"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "در انتظار بازبینی")
