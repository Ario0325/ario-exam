import io
import json
from datetime import timedelta
from unittest import mock

from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from Accounts_Module.models import User
from Exams_Module.models import Exam
from Notifications_Module.models import Notification
from Questions_Module.models import Question
from Questions_Module.payloads import build_payload

from .models import Answer, Attempt
from .services import (
    expire_overdue_attempts,
    save_answers,
    start_attempt,
    submit_attempt,
)


class HardeningBaseTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.teacher = User.objects.create_user(
            email="hardening.teacher@test.local",
            password="TestPass1404!",
            full_name="معلم پایداری",
            role=User.Role.TEACHER,
        )
        cls.student = User.objects.create_user(
            email="hardening.student@test.local",
            password="TestPass1404!",
            full_name="دانشجوی پایداری",
            role=User.Role.STUDENT,
        )
        cls.other_student = User.objects.create_user(
            email="hardening.other@test.local",
            password="TestPass1404!",
            full_name="دانشجوی دیگر",
            role=User.Role.STUDENT,
        )
        cls.exam = Exam.objects.create(
            teacher=cls.teacher,
            slug="hardening-exam",
            title="آزمون پایداری",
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
            client_id="hq1",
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
            client_id="hq2",
            type="essay",
            stem="توضیح بده.",
            points=5,
            position=2,
            payload=essay_payload,
            answer_key=essay_key,
        )
        cls.other_exam = Exam.objects.create(
            teacher=cls.teacher,
            slug="hardening-other-exam",
            title="آزمون دیگر",
            subject=Exam.Subject.PHYSICS,
            level=Exam.Level.INTRO,
            duration_minutes=30,
            attempts_allowed=0,
            status=Exam.Status.PUBLISHED,
        )


class AutosaveDeltaTests(HardeningBaseTests):
    def test_delta_save_only_writes_sent_answers_and_bumps_revision(self):
        attempt = start_attempt(self.student, self.exam)

        first = save_answers(attempt, {self.single.pk: "o1"})
        self.assertEqual(first.saved, 1)
        self.assertEqual(first.revision, 1)
        self.assertFalse(first.stale)

        second = save_answers(attempt, {self.essay.pk: "پاسخ من"})
        self.assertEqual(second.saved, 1)
        self.assertEqual(second.revision, 2)

        attempt.refresh_from_db()
        self.assertEqual(attempt.revision, 2)
        self.assertEqual(
            Answer.objects.get(attempt=attempt, question=self.single).response, "o1"
        )
        self.assertEqual(
            Answer.objects.get(attempt=attempt, question=self.essay).response,
            "پاسخ من",
        )

    def test_client_seq_replay_is_acknowledged_without_writing(self):
        attempt = start_attempt(self.student, self.exam)
        first = save_answers(attempt, {self.single.pk: "o1"}, client_seq=1000)
        self.assertEqual((first.saved, first.revision, first.stale), (1, 1, False))

        replay = save_answers(attempt, {self.single.pk: "o2"}, client_seq=1000)
        self.assertEqual((replay.saved, replay.revision, replay.stale), (0, 1, True))
        self.assertEqual(
            Answer.objects.get(attempt=attempt, question=self.single).response, "o1"
        )

        newer = save_answers(attempt, {self.single.pk: "o2"}, client_seq=1001)
        self.assertEqual((newer.saved, newer.revision, newer.stale), (1, 2, False))
        attempt.refresh_from_db()
        self.assertEqual(attempt.last_client_seq, 1001)
        self.assertEqual(
            Answer.objects.get(attempt=attempt, question=self.single).response, "o2"
        )

    def test_older_client_seq_cannot_overwrite_newer_state(self):
        attempt = start_attempt(self.student, self.exam)
        save_answers(attempt, {self.single.pk: "o2"}, client_seq=2000)

        stale = save_answers(attempt, {self.single.pk: "o1"}, client_seq=1500)

        self.assertTrue(stale.stale)
        self.assertEqual(stale.saved, 0)
        self.assertEqual(
            Answer.objects.get(attempt=attempt, question=self.single).response, "o2"
        )

    def test_flag_only_delta_preserves_the_saved_response(self):
        attempt = start_attempt(self.student, self.exam)
        save_answers(attempt, {self.single.pk: "o1"})

        result = save_answers(attempt, {}, flags={str(self.single.pk): True})

        self.assertEqual(result.saved, 1)
        answer = Answer.objects.get(attempt=attempt, question=self.single)
        self.assertEqual(answer.response, "o1")
        self.assertTrue(answer.flagged)

    def test_unknown_question_ids_are_ignored(self):
        attempt = start_attempt(self.student, self.exam)
        result = save_answers(attempt, {"999999": "x", str(self.single.pk): "o1"})
        self.assertEqual(result.saved, 1)
        self.assertEqual(Answer.objects.filter(attempt=attempt).count(), 1)

    def test_legacy_full_snapshot_without_client_seq_still_works(self):
        attempt = start_attempt(self.student, self.exam)
        self.client.force_login(self.student)
        response = self.client.post(
            reverse("attempts:autosave", args=[attempt.pk]),
            data=json.dumps({"answers": {str(self.single.pk): "o1"}, "flags": {}}),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertTrue(body["ok"])
        self.assertEqual(body["saved"], 1)
        self.assertEqual(body["revision"], 1)
        self.assertFalse(body["stale"])

    def test_autosave_endpoint_accepts_delta_with_client_seq(self):
        attempt = start_attempt(self.student, self.exam)
        self.client.force_login(self.student)
        url = reverse("attempts:autosave", args=[attempt.pk])

        first = self.client.post(
            url,
            data=json.dumps(
                {
                    "client_seq": 1765872000000,
                    "answers": {str(self.single.pk): "o1"},
                    "flags": {str(self.single.pk): True},
                }
            ),
            content_type="application/json",
        )
        self.assertEqual(first.status_code, 200)
        self.assertEqual(first.json()["saved"], 1)
        self.assertEqual(first.json()["revision"], 1)

        replay = self.client.post(
            url,
            data=json.dumps(
                {
                    "client_seq": 1765872000000,
                    "answers": {str(self.single.pk): "o2"},
                }
            ),
            content_type="application/json",
        )
        self.assertEqual(replay.status_code, 200)
        self.assertEqual(replay.json()["saved"], 0)
        self.assertTrue(replay.json()["stale"])
        self.assertEqual(replay.json()["revision"], 1)
        answer = Answer.objects.get(attempt=attempt, question=self.single)
        self.assertEqual(answer.response, "o1")
        self.assertTrue(answer.flagged)

    def test_autosave_rejects_non_numeric_client_seq(self):
        attempt = start_attempt(self.student, self.exam)
        self.client.force_login(self.student)
        response = self.client.post(
            reverse("attempts:autosave", args=[attempt.pk]),
            data=json.dumps(
                {"client_seq": "abc", "answers": {str(self.single.pk): "o1"}}
            ),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertFalse(response.json()["ok"])


class SubmitBatchTests(HardeningBaseTests):
    def test_submit_creates_missing_review_rows_and_grades_in_one_pass(self):
        attempt = start_attempt(self.student, self.exam)
        save_answers(attempt, {self.single.pk: "o1"})  # essay never opened

        result = submit_attempt(attempt)

        self.assertEqual(result.score, 5)
        self.assertEqual(result.status, Attempt.Status.SUBMITTED)
        self.assertTrue(result.needs_review)
        essay_answer = Answer.objects.get(attempt=result, question=self.essay)
        self.assertIsNone(essay_answer.awarded_points)
        self.assertIsNone(essay_answer.is_correct)
        single_answer = Answer.objects.get(attempt=result, question=self.single)
        self.assertEqual(single_answer.awarded_points, 5)
        self.assertTrue(single_answer.is_correct)

    def test_submit_is_idempotent_on_the_batch_path(self):
        attempt = start_attempt(self.student, self.exam)
        save_answers(attempt, {self.single.pk: "o2", self.essay.pk: "متن پاسخ"})

        first = submit_attempt(attempt)
        notice_count = Notification.objects.count()
        second = submit_attempt(attempt)

        self.assertEqual(first.pk, second.pk)
        self.assertEqual(second.status, Attempt.Status.SUBMITTED)
        self.assertEqual(Notification.objects.count(), notice_count)
        self.assertEqual(Answer.objects.filter(attempt=attempt).count(), 2)


class ExpirySweepTests(HardeningBaseTests):
    def test_expire_overdue_attempts_respects_the_grace_window(self):
        stale = start_attempt(self.student, self.exam)
        Attempt.objects.filter(pk=stale.pk).update(
            deadline_at=timezone.now() - timedelta(hours=30)
        )

        expired = expire_overdue_attempts(grace=timedelta(hours=24))

        self.assertEqual(expired, 1)
        stale.refresh_from_db()
        self.assertEqual(stale.status, Attempt.Status.EXPIRED)
        self.assertIsNotNone(stale.submitted_at)

    def test_recently_overdue_attempt_stays_rescuable(self):
        attempt = start_attempt(self.student, self.exam)
        Attempt.objects.filter(pk=attempt.pk).update(
            deadline_at=timezone.now() - timedelta(hours=2)
        )

        expired = expire_overdue_attempts(grace=timedelta(hours=24))

        self.assertEqual(expired, 0)
        attempt.refresh_from_db()
        self.assertEqual(attempt.status, Attempt.Status.IN_PROGRESS)

    def test_expire_can_be_limited_to_one_exam(self):
        mine = start_attempt(self.student, self.exam)
        Attempt.objects.filter(pk=mine.pk).update(
            deadline_at=timezone.now() - timedelta(hours=30)
        )
        other = Attempt.objects.create(
            exam=self.other_exam,
            student=self.other_student,
            attempt_no=1,
            deadline_at=timezone.now() - timedelta(hours=30),
            max_score=5,
        )

        expired = expire_overdue_attempts(exam=self.exam, grace=timedelta(hours=24))

        self.assertEqual(expired, 1)
        mine.refresh_from_db()
        other.refresh_from_db()
        self.assertEqual(mine.status, Attempt.Status.EXPIRED)
        self.assertEqual(other.status, Attempt.Status.IN_PROGRESS)

    def test_expire_attempts_command_reports_the_sweep(self):
        attempt = start_attempt(self.student, self.exam)
        Attempt.objects.filter(pk=attempt.pk).update(
            deadline_at=timezone.now() - timedelta(hours=30)
        )
        out = io.StringIO()

        call_command("expire_attempts", "--grace-hours", "1", stdout=out)

        self.assertIn("Expired 1", out.getvalue())
        attempt.refresh_from_db()
        self.assertEqual(attempt.status, Attempt.Status.EXPIRED)


class HealthEndpointTests(TestCase):
    def test_healthz_is_ok(self):
        response = self.client.get(reverse("core:healthz"))
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["ok"])

    def test_readyz_reports_database_up(self):
        response = self.client.get(reverse("core:readyz"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["database"], "up")

    def test_readyz_returns_503_when_database_is_down(self):
        with mock.patch("Core_Module.views.connection") as fake_connection:
            fake_connection.cursor.side_effect = RuntimeError("db down")
            response = self.client.get(reverse("core:readyz"))
        self.assertEqual(response.status_code, 503)
        self.assertFalse(response.json()["ok"])
