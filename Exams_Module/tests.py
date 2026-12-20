import json
import re
import uuid
from datetime import timedelta

from django.contrib.messages import get_messages
from django.db import connection
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from Accounts_Module.models import User
from Attempts_Module.models import Answer, Attempt
from Notifications_Module.models import Notification
from Questions_Module.models import Question
from Questions_Module.payloads import to_builder_question

from .models import Bookmark, Exam
from .selectors import student_dashboard_context


class BuilderFlowTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.teacher = User.objects.create_user(
            email="builder@test.local",
            password="TestPass1404!",
            full_name="معلم سازنده",
            role=User.Role.TEACHER,
        )
        cls.other_teacher = User.objects.create_user(
            email="other.teacher@test.local",
            password="TestPass1404!",
            full_name="معلم دیگر",
            role=User.Role.TEACHER,
        )
        cls.student = User.objects.create_user(
            email="builder.student@test.local",
            password="TestPass1404!",
            full_name="دانشجوی آزمایشی",
            role=User.Role.STUDENT,
        )

    def _payload(self):
        return {
            "draft_id": str(uuid.uuid4()),
            "title": "آزمون ساخته‌شده با سازنده",
            "settings": {
                "subject": "math",
                "level": "intermediate",
                "duration": 30,
                "attempts": 1,
                "shuffle": False,
                "shuffleOptions": False,
                "showAnswers": True,
                "requireAll": False,
                "description": "توضیح آزمون آزمایشی",
            },
            "questions": [
                {
                    "id": "client-1",
                    "type": "single",
                    "stem": "۲ + ۲ چند است؟",
                    "topic": "حساب",
                    "points": 5,
                    "options": [
                        {"text": "۴", "correct": True},
                        {"text": "۵"},
                    ],
                },
                {
                    "id": "client-2",
                    "type": "truefalse",
                    "stem": "زمین گرد است.",
                    "topic": "عمومی",
                    "points": 5,
                    "answer": True,
                },
            ],
        }

    def _save(self):
        self.client.force_login(self.teacher)
        return self.client.post(
            reverse("exams:draft_save"),
            data=json.dumps(self._payload()),
            content_type="application/json",
        )

    def _post_draft(self, payload):
        self.client.force_login(self.teacher)
        if payload.get("exam_id") and "revision" not in payload:
            payload["revision"] = Exam.objects.get(pk=payload["exam_id"]).revision
        return self.client.post(
            reverse("exams:draft_save"),
            data=json.dumps(payload),
            content_type="application/json",
        )

    def test_stale_draft_cannot_overwrite_newer_teacher_changes(self):
        saved = self._save().json()
        payload = self._payload()
        payload["exam_id"] = saved["exam_id"]
        payload["revision"] = saved.get("revision", 1)
        payload["title"] = "نسخهٔ جدید"
        first = self._post_draft(payload)
        self.assertEqual(first.status_code, 200)
        payload["title"] = "نسخهٔ قدیمی از تب دیگر"
        payload["questions"][0]["points"] = 20

        stale = self._post_draft(payload)

        self.assertEqual(stale.status_code, 409)
        exam = Exam.objects.get(pk=saved["exam_id"])
        self.assertEqual(exam.title, "نسخهٔ جدید")
        self.assertEqual(exam.total_points, 10)
        self.assertEqual(stale.json()["revision"], first.json()["revision"])

    def test_existing_draft_requires_a_valid_revision(self):
        saved = self._save().json()
        for revision in (None, "1", True, -1):
            with self.subTest(revision=revision):
                payload = self._payload()
                payload["exam_id"] = saved["exam_id"]
                payload["revision"] = revision
                response = self._post_draft(payload)
                self.assertEqual(response.status_code, 400)
        exam = Exam.objects.get(pk=saved["exam_id"])
        self.assertEqual(exam.title, "آزمون ساخته‌شده با سازنده")

    def test_retried_initial_save_does_not_create_a_second_exam(self):
        payload = self._payload()
        payload["draft_id"] = "904724c3-e280-4eb2-a926-817a56a28b3b"
        first = self._post_draft(payload)
        self.assertEqual(first.status_code, 200)
        payload["title"] = "درخواست تکراری بدون تأیید پاسخ قبلی"

        repeated = self._post_draft(payload)

        self.assertEqual(repeated.status_code, 409)
        self.assertEqual(repeated.json()["exam_id"], first.json()["exam_id"])
        self.assertEqual(Exam.objects.filter(teacher=self.teacher).count(), 1)
        self.assertEqual(Exam.objects.get(pk=first.json()["exam_id"]).title, "آزمون ساخته‌شده با سازنده")
        resumed = self.client.get(reverse("exams:builder_new"), {"draft": payload["draft_id"]})
        self.assertRedirects(resumed, first.json()["edit_url"])

    def test_initial_save_requires_a_valid_draft_identifier(self):
        for token in (None, "", "bad-id", 123):
            with self.subTest(token=token):
                payload = self._payload()
                payload["draft_id"] = token
                response = self._post_draft(payload)
                self.assertEqual(response.status_code, 400)
        self.assertFalse(Exam.objects.filter(teacher=self.teacher).exists())

    def test_teacher_saves_draft_and_questions(self):
        response = self._save()
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertTrue(data["ok"])
        exam = Exam.objects.get(pk=data["exam_id"])
        self.assertEqual(exam.teacher, self.teacher)
        self.assertEqual(exam.status, Exam.Status.DRAFT)
        self.assertEqual(exam.questions.count(), 2)
        self.assertEqual(exam.total_points, 10)
        self.assertEqual(data["question_count"], 2)
        self.assertTrue(Question.objects.filter(exam=exam, client_id="client-1").exists())

    def test_autosave_keeps_complete_questions_when_one_is_half_typed(self):
        # The builder posts on every keystroke, so a question whose options are
        # still blank is the normal state of the editor, not a failed request.
        payload = self._payload()
        payload["questions"].append(
            {
                "id": "client-3",
                "type": "single",
                "stem": "سؤال نیمه‌کاره",
                "points": 5,
                "options": [{"text": "", "correct": True}, {"text": ""}],
            }
        )
        response = self._post_draft(payload)
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["question_count"], 2)
        self.assertEqual(data["incomplete"], 1)
        exam = Exam.objects.get(pk=data["exam_id"])
        self.assertFalse(Question.objects.filter(exam=exam, client_id="client-3").exists())

        payload["exam_id"] = data["exam_id"]
        payload["questions"][2]["options"] = [
            {"text": "۶", "correct": True},
            {"text": "۷"},
        ]
        data = self._post_draft(payload).json()
        self.assertEqual(data["incomplete"], 0)
        self.assertEqual(data["question_count"], 3)

    def test_autosave_does_not_delete_question_that_became_incomplete(self):
        exam_id = self._save().json()["exam_id"]
        exam = Exam.objects.get(pk=exam_id)
        payload = self._payload()
        payload["exam_id"] = exam_id
        payload["questions"][0]["options"] = [
            {"text": "", "correct": True},
            {"text": ""},
        ]
        data = self._post_draft(payload).json()
        self.assertEqual(data["incomplete"], 1)
        self.assertTrue(
            Question.objects.filter(exam=exam, client_id="client-1", stem="۲ + ۲ چند است؟").exists(),
            "the last complete version has to survive a half-typed edit",
        )

    def test_publish_rejects_question_without_text(self):
        payload = self._payload()
        payload["questions"][0]["stem"] = "   "
        exam = Exam.objects.get(pk=self._post_draft(payload).json()["exam_id"])
        response = self.client.post(reverse("exams:publish", args=[exam.slug]))
        self.assertEqual(response.status_code, 400)
        self.assertIn("بدون متن", response.json()["error"])
        exam.refresh_from_db()
        self.assertEqual(exam.status, Exam.Status.DRAFT)

    def test_student_cannot_save_draft(self):
        self.client.force_login(self.student)
        response = self.client.post(
            reverse("exams:draft_save"),
            data=json.dumps(self._payload()),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 403)

    def test_publish_makes_exam_public(self):
        exam_id = self._save().json()["exam_id"]
        exam = Exam.objects.get(pk=exam_id)
        response = self.client.post(reverse("exams:publish", args=[exam.slug]))
        self.assertEqual(response.status_code, 200)
        exam.refresh_from_db()
        self.assertEqual(exam.status, Exam.Status.PUBLISHED)
        self.assertIsNotNone(exam.published_at)

        self.client.force_login(self.student)
        catalog = self.client.get(reverse("exams:list"))
        self.assertContains(catalog, exam.title)
        detail = self.client.get(reverse("exams:detail", args=[exam.slug]))
        self.assertEqual(detail.status_code, 200)

    def test_draft_is_hidden_from_students(self):
        exam_id = self._save().json()["exam_id"]
        exam = Exam.objects.get(pk=exam_id)
        self.client.force_login(self.student)
        response = self.client.get(reverse("exams:detail", args=[exam.slug]))
        self.assertEqual(response.status_code, 404)
        catalog = self.client.get(reverse("exams:list"))
        self.assertNotContains(catalog, exam.title)

    def test_other_teacher_cannot_manage_foreign_exam(self):
        exam_id = self._save().json()["exam_id"]
        exam = Exam.objects.get(pk=exam_id)
        self.client.force_login(self.other_teacher)
        self.assertEqual(
            self.client.get(reverse("exams:manage", args=[exam.slug])).status_code, 404
        )
        self.assertEqual(
            self.client.post(reverse("exams:publish", args=[exam.slug])).status_code, 404
        )
        self.assertEqual(
            self.client.post(reverse("exams:delete", args=[exam.slug])).status_code, 404
        )

    def test_student_gets_403_on_teacher_pages_before_ownership_check(self):
        exam_id = self._save().json()["exam_id"]
        exam = Exam.objects.get(pk=exam_id)
        self.client.force_login(self.student)
        # The role gate has to answer before the exam lookup, otherwise a student
        # learns which slugs exist from the 403/404 difference.
        for name in ("exams:manage", "exams:builder_edit"):
            with self.subTest(name=name):
                self.assertEqual(
                    self.client.get(reverse(name, args=[exam.slug])).status_code, 403
                )

    def test_catalog_filters_and_search(self):
        exam_id = self._save().json()["exam_id"]
        exam = Exam.objects.get(pk=exam_id)
        self.client.post(reverse("exams:publish", args=[exam.slug]))
        response = self.client.get(reverse("exams:list"), {"q": "ساخته‌شده"})
        self.assertContains(response, exam.title)
        response = self.client.get(reverse("exams:list"), {"subject": "programming"})
        self.assertNotContains(response, exam.title)
        response = self.client.get(reverse("exams:list"), {"level": "intermediate"})
        self.assertContains(response, exam.title)

    def test_builder_requires_teacher_role(self):
        self.client.force_login(self.student)
        self.assertEqual(
            self.client.get(reverse("exams:builder_new")).status_code, 403
        )
        self.assertEqual(
            self.client.get(reverse("exams:teacher_dashboard")).status_code, 403
        )

    def test_permission_denied_uses_themed_page(self):
        self.client.force_login(self.student)
        response = self.client.get(reverse("exams:builder_new"))
        self.assertContains(response, "error-page", status_code=403)
        self.assertContains(response, "اجازه‌ی دسترسی ندارید", status_code=403)
        self.assertContains(response, 'content="noindex, follow"', status_code=403)

    def test_builder_page_does_not_expose_other_teachers_drafts(self):
        exam_id = self._save().json()["exam_id"]
        exam = Exam.objects.get(pk=exam_id)
        self.client.force_login(self.other_teacher)
        response = self.client.get(reverse("exams:builder_edit", args=[exam.slug]))
        self.assertEqual(response.status_code, 404)

    def test_graded_questions_stay_locked_once_an_attempt_exists(self):
        exam = Exam.objects.get(pk=self._save().json()["exam_id"])
        self.client.post(reverse("exams:publish", args=[exam.slug]))
        student = User.objects.create_user(
            email="locked.student@test.local",
            password="TestPass1404!",
            full_name="دانشجوی قفل",
            role=User.Role.STUDENT,
        )
        attempt = Attempt.objects.create(
            exam=exam,
            student=student,
            deadline_at=timezone.now() + timedelta(minutes=30),
            max_score=10,
        )
        answered = exam.questions.get(client_id="client-1")
        Answer.objects.create(attempt=attempt, question=answered, response="o1")

        def save(mutate):
            payload = self._payload()
            payload["exam_id"] = exam.pk
            payload["revision"] = Exam.objects.get(pk=exam.pk).revision
            mutate(payload)
            return self.client.post(
                reverse("exams:draft_save"),
                data=json.dumps(payload),
                content_type="application/json",
            )

        changed = save(lambda payload: payload["questions"][0].__setitem__("points", 20))
        self.assertEqual(changed.status_code, 400)
        self.assertIn("قفل است", changed.json()["error"])
        answered.refresh_from_db()
        self.assertEqual(answered.points, 5)

        renamed = save(
            lambda payload: payload.__setitem__("title", "عنوان تازه‌ی بدون ریسک")
        )
        self.assertEqual(renamed.status_code, 200)
        exam.refresh_from_db()
        self.assertEqual(exam.title, "عنوان تازه‌ی بدون ریسک")
        self.assertEqual(exam.questions.count(), 2)

    def test_started_exam_locks_questions_even_before_first_answer(self):
        for change in ("add", "remove", "reorder", "points", "key", "stem"):
            with self.subTest(change=change):
                exam = Exam.objects.get(pk=self._save().json()["exam_id"])
                question_ids = list(exam.questions.values_list("pk", flat=True))
                attempt = Attempt.objects.create(
                    exam=exam, student=self.student, max_score=10,
                    question_order=question_ids,
                    deadline_at=timezone.now() + timedelta(minutes=30),
                )
                payload = self._payload()
                payload["exam_id"] = exam.pk
                payload["title"] = "نباید در درخواست نامعتبر ذخیره شود"
                questions = payload["questions"]
                if change == "add":
                    questions.append({"id": "new", "type": "truefalse",
                                      "stem": "سؤال تازه", "points": 5, "answer": True})
                elif change == "remove":
                    questions.pop()
                elif change == "reorder":
                    questions.reverse()
                elif change == "points":
                    questions[0]["points"] = 20
                elif change == "key":
                    questions[1]["answer"] = False
                else:
                    questions[0]["stem"] = "متن عوض‌شده"

                response = self._post_draft(payload)

                self.assertEqual(response.status_code, 400)
                exam.refresh_from_db()
                attempt.refresh_from_db()
                self.assertEqual(exam.title, "آزمون ساخته‌شده با سازنده")
                self.assertEqual(list(exam.questions.values_list("pk", flat=True)), question_ids)
                self.assertEqual(exam.total_points, 10)
                self.assertEqual(exam.questions.get(client_id="client-2").answer_key, {"value": True})
                self.assertEqual(exam.questions.get(client_id="client-1").stem, "۲ + ۲ چند است؟")
                self.assertEqual(attempt.question_order, question_ids)
                self.assertEqual(attempt.max_score, 10)
                self.assertFalse(attempt.answers.exists())

    def test_explanation_survives_a_builder_round_trip(self):
        self.client.force_login(self.teacher)
        payload = self._payload()
        payload["questions"][0]["explanation"] = "جمع ۲ و ۲ برابر ۴ است."
        response = self.client.post(
            reverse("exams:draft_save"),
            data=json.dumps(payload),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        exam = Exam.objects.get(pk=response.json()["exam_id"])
        question = exam.questions.get(client_id="client-1")
        self.assertEqual(question.explanation, "جمع ۲ و ۲ برابر ۴ است.")
        self.assertEqual(
            to_builder_question(question)["explanation"], "جمع ۲ و ۲ برابر ۴ است."
        )

    def test_jalali_schedule_is_parsed_and_validated(self):
        self.client.force_login(self.teacher)

        def save(starts, ends):
            payload = self._payload()
            payload["settings"]["startsAt"] = starts
            payload["settings"]["endsAt"] = ends
            if getattr(self, "exam_id", None):
                payload["exam_id"] = self.exam_id
                payload["revision"] = Exam.objects.get(pk=self.exam_id).revision
            return self.client.post(
                reverse("exams:draft_save"),
                data=json.dumps(payload),
                content_type="application/json",
            )

        created = save("۱۴۰۴/۰۸/۲۰ ۰۹:۳۰", "۱۴۰۴/۰۸/۲۵ ۲۳:۵۹")
        self.assertEqual(created.status_code, 200)
        self.exam_id = created.json()["exam_id"]
        exam = Exam.objects.get(pk=self.exam_id)
        self.assertEqual(
            timezone.localtime(exam.starts_at).strftime("%Y-%m-%d %H:%M"),
            "2025-11-11 09:30",
        )
        self.assertTrue(exam.ends_at > exam.starts_at)

        broken = save("۱۴۰۴/۰۸/۲۵ ۰۹:۳۰", "۱۴۰۴/۰۸/۲۰ ۰۹:۳۰")
        self.assertEqual(broken.status_code, 400)
        self.assertIn("مهلت پایان", broken.json()["error"])

        malformed = save("۱۴۰۴/۰۸/۲۰", "")
        self.assertEqual(malformed.status_code, 400)
        self.assertIn("قالب تاریخ", malformed.json()["error"])
        exam.refresh_from_db()
        self.assertEqual(
            timezone.localtime(exam.starts_at).strftime("%Y-%m-%d %H:%M"),
            "2025-11-11 09:30",
        )

    def test_publish_notifies_only_students_who_wait_for_the_exam(self):
        exam_id = self._save().json()["exam_id"]
        exam = Exam.objects.get(pk=exam_id)
        Bookmark.objects.create(student=self.student, exam=exam)
        stranger = User.objects.create_user(
            email="stranger@test.local",
            password="TestPass1404!",
            full_name="بی‌خبر",
            role=User.Role.STUDENT,
        )
        self.client.post(reverse("exams:publish", args=[exam.slug]))
        exam.refresh_from_db()
        self.assertEqual(exam.status, Exam.Status.PUBLISHED)

        waiting = Notification.objects.filter(recipient=self.student)
        self.assertEqual(waiting.count(), 1)
        self.assertEqual(waiting[0].kind, Notification.Kind.EXAM)
        self.assertEqual(waiting[0].url, exam.get_absolute_url())
        self.assertIn(exam.title, waiting[0].title)
        self.assertFalse(Notification.objects.filter(recipient=stranger).exists())

        self.client.post(reverse("exams:publish", args=[exam.slug]))
        self.assertEqual(Notification.objects.filter(recipient=self.student).count(), 1)

    def test_catalog_saved_filter_shows_only_bookmarked_exams(self):
        exam_id = self._save().json()["exam_id"]
        exam = Exam.objects.get(pk=exam_id)
        self.client.post(reverse("exams:publish", args=[exam.slug]))
        other = Exam.objects.create(
            teacher=self.teacher,
            slug="unbookmarked-exam",
            title="آزمون نشان‌نکرده",
            subject=Exam.Subject.MATH,
            level=Exam.Level.INTERMEDIATE,
            duration_minutes=20,
            status=Exam.Status.PUBLISHED,
            published_at=timezone.now(),
        )
        Bookmark.objects.create(student=self.student, exam=exam)
        self.client.force_login(self.student)

        saved = self.client.get(reverse("exams:list"), {"saved": "1"})
        self.assertContains(saved, exam.title)
        self.assertNotContains(saved, other.title)
        self.assertEqual(saved.context["total_count"], 1)
        self.assertContains(saved, "نشان‌شده‌های من")

        self.client.logout()
        anonymous = self.client.get(reverse("exams:list"), {"saved": "1"})
        self.assertEqual(anonymous.context["total_count"], 0)
        self.assertNotContains(anonymous, exam.title)


class TeacherResultsViewsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.teacher = User.objects.create_user(
            email="export.teacher@test.local",
            password="TestPass1404!",
            full_name="معلم صادرکننده",
            role=User.Role.TEACHER,
        )
        cls.other_teacher = User.objects.create_user(
            email="export.other@test.local",
            password="TestPass1404!",
            full_name="معلم دیگر",
            role=User.Role.TEACHER,
        )
        cls.exam = Exam.objects.create(
            teacher=cls.teacher,
            slug="export-exam",
            title="آزمون خروجی",
            subject=Exam.Subject.MATH,
            level=Exam.Level.INTERMEDIATE,
            duration_minutes=20,
            attempts_allowed=0,
            status=Exam.Status.PUBLISHED,
            published_at=timezone.now(),
        )
        Question.objects.create(
            exam=cls.exam,
            client_id="c1",
            type="single",
            stem="سؤالِ محرمانه",
            points=4,
            position=1,
            payload={"options": [{"id": "o1", "text": "یک"}]},
            answer_key={"correct_id": "o1"},
        )
        cls.students = []
        for index in range(1, 13):
            student = User.objects.create_user(
                email=f"export.student{index}@test.local",
                password="TestPass1404!",
                full_name=f"دانشجوی شماره {index}",
                role=User.Role.STUDENT,
            )
            cls.students.append(student)
            Attempt.objects.create(
                exam=cls.exam,
                student=student,
                attempt_no=1,
                status=Attempt.Status.GRADED,
                deadline_at=timezone.now() + timedelta(minutes=20),
                submitted_at=timezone.now(),
                score=3,
                max_score=4,
                needs_review=index == 1,
            )

    def test_results_csv_exports_scores_and_never_answers(self):
        self.client.force_login(self.teacher)
        response = self.client.get(reverse("exams:results_csv", args=[self.exam.slug]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "text/csv; charset=utf-8")
        self.assertIn("attachment", response["Content-Disposition"])
        body = response.content.decode("utf-8")
        self.assertTrue(body.startswith("\ufeff"), "Excel needs a BOM for Persian")
        self.assertIn("دانشجوی شماره 1", body)
        self.assertIn("export.student1@test.local", body)
        self.assertIn("75.0", body)
        self.assertNotIn("سؤالِ محرمانه", body)
        self.assertNotIn("correct_id", body)

    def test_results_csv_is_closed_to_strangers(self):
        url = reverse("exams:results_csv", args=[self.exam.slug])
        self.client.force_login(self.other_teacher)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.client.force_login(self.students[0])
        self.assertEqual(self.client.get(url).status_code, 403)

    def test_results_csv_filename_is_header_safe_for_persian_slugs(self):
        exam = Exam.objects.create(
            teacher=self.teacher,
            slug="آزمون-فارسی",
            title="آزمون خروجی فارسی",
            subject=Exam.Subject.MATH,
            level=Exam.Level.INTERMEDIATE,
            duration_minutes=20,
            attempts_allowed=0,
            status=Exam.Status.PUBLISHED,
            published_at=timezone.now(),
        )
        self.client.force_login(self.teacher)
        response = self.client.get(reverse("exams:results_csv", args=[exam.slug]))
        disposition = response["Content-Disposition"]
        # Slugs are kept in Persian, so the bare filename has to stay ASCII or the
        # header itself breaks; the readable name rides along as RFC 5987.
        self.assertTrue(disposition.isascii(), disposition)
        self.assertIn("filename*=UTF-8''", disposition)
        plain = re.search(r'filename="([^"]+)"', disposition).group(1)
        self.assertTrue(plain.endswith("-results.csv"), plain)

    def test_manage_results_paginate_and_filter_on_the_server(self):
        self.client.force_login(self.teacher)
        url = reverse("exams:manage", args=[self.exam.slug])
        first = self.client.get(url)
        self.assertEqual(first.context["row_total"], 12)
        self.assertEqual(len(first.context["row_items"]), 10)
        second = self.client.get(f"{url}?page=2")
        self.assertEqual(len(second.context["row_items"]), 2)

        searched = self.client.get(f"{url}?student=STUDENT11")
        self.assertEqual(searched.context["row_total"], 1)
        pending = self.client.get(f"{url}?state=pending")
        self.assertEqual(pending.context["row_total"], 1)
        reviewed = self.client.get(f"{url}?state=reviewed")
        self.assertEqual(reviewed.context["row_total"], 11)

    def test_review_queue_pages_and_shows_blank_answers(self):
        question = self.exam.questions.get()
        attempts = list(Attempt.objects.order_by("pk"))
        for index, attempt in enumerate(attempts):
            attempt.submitted_at = timezone.now() - timedelta(minutes=index)
            attempt.save(update_fields=["submitted_at"])
            Answer.objects.create(
                attempt=attempt,
                question=question,
                response="" if index % 3 == 0 else f"پاسخ تشریحی {index}",
                is_correct=None,
            )
        self.client.force_login(self.teacher)
        url = reverse("exams:manage", args=[self.exam.slug])
        first = self.client.get(url)
        self.assertEqual(first.context["review_total"], 12)
        self.assertEqual(len(first.context["review_items"]), 10)
        self.assertEqual(
            [row["blank"] for row in first.context["review_items"]][:4],
            [True, False, False, True],
        )
        self.assertContains(first, "دانشجو برای این سؤال پاسخی ثبت نکرده است")
        second = self.client.get(f"{url}?rp=2")
        self.assertEqual(len(second.context["review_items"]), 2)

    def test_hardening_indexes_exist_in_the_database(self):
        if connection.vendor != "sqlite":
            self.skipTest("index names are read from sqlite_master")
        with connection.cursor() as cursor:
            cursor.execute("SELECT name FROM sqlite_master WHERE type='index'")
            names = {row[0] for row in cursor.fetchall()}
        expected = {
            "attempt_deadline",
            "attempt_exam_review",
            "attempt_exam_student_status",
            "exam_archive_status",
            "exam_status_published",
            "exam_teacher_status",
            "notif_recipient_read",
            "question_exam_position",
        }
        self.assertTrue(expected.issubset(names), sorted(expected - names))


class ExamArchiveTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.teacher = User.objects.create_user(
            email="archive.teacher@test.local",
            password="TestPass1404!",
            full_name="معلم بایگانی",
            role=User.Role.TEACHER,
        )
        cls.student = User.objects.create_user(
            email="archive.student@test.local",
            password="TestPass1404!",
            full_name="دانشجوی بایگانی",
            role=User.Role.STUDENT,
        )
        cls.used = cls._exam("archived-exam", "آزمون بایگانی‌شدنی")
        cls.fresh = cls._exam("deletable-exam", "آزمون بدون پاسخ")
        Attempt.objects.create(
            exam=cls.used,
            student=cls.student,
            attempt_no=1,
            status=Attempt.Status.GRADED,
            deadline_at=timezone.now() + timedelta(minutes=20),
            submitted_at=timezone.now(),
            score=5,
            max_score=5,
        )

    @classmethod
    def _exam(cls, slug, title):
        exam = Exam.objects.create(
            teacher=cls.teacher,
            slug=slug,
            title=title,
            subject=Exam.Subject.MATH,
            level=Exam.Level.INTERMEDIATE,
            duration_minutes=20,
            status=Exam.Status.PUBLISHED,
            published_at=timezone.now(),
        )
        Question.objects.create(
            exam=exam,
            client_id="c1",
            type="single",
            stem="سؤال ساده",
            points=5,
            position=1,
            payload={"options": [{"id": "o1", "text": "یک"}]},
            answer_key={"correct_id": "o1"},
        )
        return exam

    def test_archive_hides_the_exam_but_keeps_the_report_card(self):
        self.client.force_login(self.teacher)
        response = self.client.post(reverse("exams:archive", args=[self.used.slug]))
        self.assertEqual(response.status_code, 302)
        self.used.refresh_from_db()
        self.assertTrue(self.used.is_archived)
        self.assertIsNotNone(self.used.archived_at)
        self.assertFalse(self.used.is_open)

        self.client.force_login(self.student)
        catalog = self.client.get(reverse("exams:list"))
        self.assertNotContains(catalog, self.used.title)
        detail = self.client.get(reverse("exams:detail", args=[self.used.slug]))
        self.assertEqual(detail.status_code, 200)
        self.assertContains(detail, "معلم این آزمون را بایگانی کرده است")
        self.assertEqual(detail.context["meta"]["robots"], "noindex, follow")

        take = self.client.get(reverse("attempts:take", args=[self.used.slug]))
        self.assertEqual(take.status_code, 302)
        self.assertEqual(Attempt.objects.filter(exam=self.used).count(), 1)

    def test_deleting_an_exam_with_report_cards_is_refused(self):
        self.client.force_login(self.teacher)
        response = self.client.post(reverse("exams:delete", args=[self.used.slug]))
        self.assertRedirects(response, reverse("exams:teacher_dashboard"))
        stored = [item.message for item in get_messages(response.wsgi_request)]
        self.assertTrue(any("بایگانی" in text for text in stored))
        self.assertTrue(Exam.objects.filter(pk=self.used.pk).exists())
        self.assertTrue(Attempt.objects.filter(exam=self.used).exists())

    def test_delete_removes_an_exam_nobody_has_taken(self):
        self.client.force_login(self.teacher)
        response = self.client.post(reverse("exams:delete", args=[self.fresh.slug]))
        self.assertRedirects(response, reverse("exams:teacher_dashboard"))
        self.assertFalse(Exam.objects.filter(pk=self.fresh.pk).exists())

    def test_dashboard_splits_active_and_archived_lists(self):
        self.client.force_login(self.teacher)
        self.client.post(reverse("exams:archive", args=[self.used.slug]))

        active = self.client.get(reverse("exams:teacher_dashboard"))
        self.assertFalse(active.context["archived_view"])
        self.assertEqual(active.context["active_count"], 1)
        self.assertEqual(active.context["archived_count"], 1)
        titles = [row["exam"].title for row in active.context["exam_rows"]]
        self.assertEqual(titles, [self.fresh.title])

        archived = self.client.get(reverse("exams:teacher_dashboard"), {"view": "archived"})
        self.assertTrue(archived.context["archived_view"])
        titles = [row["exam"].title for row in archived.context["exam_rows"]]
        self.assertEqual(titles, [self.used.title])
        self.assertEqual(archived.context["exam_rows"][0]["status_label"], "بایگانی‌شده")
        self.assertContains(archived, "بازگردانی آزمون")

    def test_restore_puts_the_exam_back_in_the_catalog(self):
        self.client.force_login(self.teacher)
        self.client.post(reverse("exams:archive", args=[self.used.slug]))
        response = self.client.post(reverse("exams:restore", args=[self.used.slug]))
        self.assertEqual(response.status_code, 302)
        self.used.refresh_from_db()
        self.assertFalse(self.used.is_archived)
        self.assertIsNone(self.used.archived_at)
        self.assertTrue(self.used.is_open)

        self.client.force_login(self.student)
        self.assertContains(self.client.get(reverse("exams:list")), self.used.title)

    def test_archived_exam_cannot_be_published(self):
        self.client.force_login(self.teacher)
        self.client.post(reverse("exams:archive", args=[self.fresh.slug]))
        response = self.client.post(reverse("exams:publish", args=[self.fresh.slug]))
        self.assertEqual(response.status_code, 400)
        self.assertIn("بایگانی", response.json()["error"])

    def test_other_teacher_cannot_archive_foreign_exam(self):
        stranger = User.objects.create_user(
            email="archive.stranger@test.local",
            password="TestPass1404!",
            full_name="معلم غریبه",
            role=User.Role.TEACHER,
        )
        self.client.force_login(stranger)
        for name in ("archive", "restore"):
            self.assertEqual(
                self.client.post(reverse(f"exams:{name}", args=[self.used.slug])).status_code,
                404,
            )
        self.used.refresh_from_db()
        self.assertFalse(self.used.is_archived)


class WeeklyGoalTests(TestCase):
    """The dashboard target has to come from the student's own history."""

    @classmethod
    def setUpTestData(cls):
        cls.teacher = User.objects.create_user(
            email="goal.teacher@test.local",
            password="TestPass1404!",
            full_name="معلم هدف",
            role=User.Role.TEACHER,
        )
        cls.exam = Exam.objects.create(
            teacher=cls.teacher,
            slug="goal-exam",
            title="آزمون هدف",
            subject=Exam.Subject.MATH,
            level=Exam.Level.INTERMEDIATE,
            duration_minutes=20,
            status=Exam.Status.PUBLISHED,
            published_at=timezone.now(),
        )

    def _student(self, email):
        return User.objects.create_user(
            email=email,
            password="TestPass1404!",
            full_name="دانشجوی هدف",
            role=User.Role.STUDENT,
        )

    def _finish(self, student, count, days_ago):
        moment = timezone.now() - timedelta(days=days_ago)
        for number in range(1, count + 1):
            Attempt.objects.create(
                exam=self.exam,
                student=student,
                attempt_no=number,
                status=Attempt.Status.GRADED,
                deadline_at=moment,
                submitted_at=moment,
                score=5,
                max_score=10,
            )

    def test_a_brand_new_account_gets_the_reachable_first_target(self):
        goal = student_dashboard_context(self._student("new@test.local"))["goal"]
        self.assertEqual(goal["target"], 3)
        self.assertEqual(goal["done"], 0)

    def test_a_busy_week_raises_the_target_and_completes_it(self):
        busy = self._student("busy@test.local")
        self._finish(busy, 8, 1)
        goal = student_dashboard_context(busy)["goal"]
        self.assertEqual(goal["target"], 8)
        self.assertEqual(goal["done"], 8)
        self.assertEqual(goal["percent"], 100)

    def test_a_dormant_account_is_not_asked_for_the_moon(self):
        occasional = self._student("slow@test.local")
        self._finish(occasional, 1, 40)
        goal = student_dashboard_context(occasional)["goal"]
        self.assertEqual(goal["target"], 2)
        self.assertEqual(goal["done"], 0)

    def test_dashboard_points_at_the_attempt_that_is_still_open(self):
        student = self._student("active@test.local")
        attempt = Attempt.objects.create(
            exam=self.exam,
            student=student,
            attempt_no=1,
            deadline_at=timezone.now() + timedelta(minutes=12),
        )
        context = student_dashboard_context(student)
        self.assertEqual(context["active_attempt"].pk, attempt.pk)

    def test_dashboard_does_not_offer_an_attempt_past_its_deadline(self):
        student = self._student("late@test.local")
        Attempt.objects.create(
            exam=self.exam,
            student=student,
            attempt_no=1,
            deadline_at=timezone.now() - timedelta(minutes=1),
        )
        self.assertIsNone(student_dashboard_context(student)["active_attempt"])


class ExamDuplicateTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.teacher = User.objects.create_user(
            email="duplicate@test.local",
            password="TestPass1404!",
            full_name="معلم تکثیر",
            role=User.Role.TEACHER,
        )
        cls.other_teacher = User.objects.create_user(
            email="duplicate.other@test.local",
            password="TestPass1404!",
            full_name="معلم دیگر",
            role=User.Role.TEACHER,
        )
        cls.student = User.objects.create_user(
            email="duplicate.student@test.local",
            password="TestPass1404!",
            full_name="دانشجوی تکثیر",
            role=User.Role.STUDENT,
        )
        cls.exam = Exam.objects.create(
            teacher=cls.teacher,
            title="آزمون منبع",
            slug="duplicate-source",
            description="توضیح منبع",
            subject=Exam.Subject.PHYSICS,
            level=Exam.Level.ADVANCED,
            duration_minutes=55,
            attempts_allowed=3,
            shuffle_questions=True,
            shuffle_options=True,
            show_answers=False,
            require_all=True,
            status=Exam.Status.PUBLISHED,
            published_at=timezone.now(),
            starts_at=timezone.now() - timedelta(days=2),
            ends_at=timezone.now() + timedelta(days=2),
            is_archived=True,
            archived_at=timezone.now(),
            revision=7,
        )
        cls.question = Question.objects.create(
            exam=cls.exam,
            client_id="source-question",
            type="single",
            stem="سؤال منبع",
            topic="مبحث منبع",
            points=8,
            position=1,
            payload={"options": [{"id": "o1", "text": "درست"}, {"id": "o2", "text": "غلط"}]},
            answer_key={"correct_id": "o1"},
            explanation="توضیح پاسخ",
        )
        Attempt.objects.create(
            exam=cls.exam,
            student=cls.student,
            attempt_no=1,
            deadline_at=timezone.now(),
            max_score=8,
        )
        Bookmark.objects.create(student=cls.student, exam=cls.exam)

    def test_duplicate_is_an_independent_draft(self):
        self.client.force_login(self.teacher)
        response = self.client.post(
            reverse("exams:duplicate", args=[self.exam.slug])
        )
        self.assertEqual(response.status_code, 302)
        copy = Exam.objects.exclude(pk=self.exam.pk).get(teacher=self.teacher)

        self.assertEqual(copy.status, Exam.Status.DRAFT)
        self.assertFalse(copy.published_at)
        self.assertIsNone(copy.starts_at)
        self.assertIsNone(copy.ends_at)
        self.assertFalse(copy.is_archived)
        self.assertIsNone(copy.archived_at)
        self.assertEqual(copy.revision, 0)
        self.assertNotEqual(copy.draft_id, self.exam.draft_id)
        self.assertEqual(
            response.url, reverse("exams:builder_edit", args=[copy.slug])
        )

        # Settings travel, results/attempts/bookmarks do not.
        for field in (
            "description",
            "subject",
            "level",
            "duration_minutes",
            "attempts_allowed",
            "shuffle_questions",
            "shuffle_options",
            "show_answers",
            "require_all",
        ):
            self.assertEqual(getattr(copy, field), getattr(self.exam, field))
        self.assertFalse(copy.attempts.exists())
        self.assertFalse(copy.bookmarks.exists())

        source_question = self.exam.questions.get(pk=self.question.pk)
        copied = copy.questions.get()
        self.assertNotEqual(copied.pk, source_question.pk)
        self.assertEqual(copied.stem, source_question.stem)
        self.assertEqual(copied.answer_key, source_question.answer_key)
        self.assertEqual(copied.payload, source_question.payload)
        self.assertNotEqual(copied.client_id, source_question.client_id)

    def test_editing_or_deleting_the_source_leaves_the_copy_alone(self):
        self.client.force_login(self.teacher)
        self.client.post(reverse("exams:duplicate", args=[self.exam.slug]))
        copy = Exam.objects.exclude(pk=self.exam.pk).get(teacher=self.teacher)
        copied = copy.questions.get()

        self.question.stem = "متن عوض شد"
        self.question.answer_key = {"correct_id": "o2"}
        self.question.save()
        copied.refresh_from_db()
        self.assertEqual(copied.stem, "سؤال منبع")
        self.assertEqual(copied.answer_key, {"correct_id": "o1"})

        self.question.delete()
        self.assertTrue(copy.questions.filter(pk=copied.pk).exists())

    def test_only_the_owner_can_duplicate(self):
        self.client.force_login(self.other_teacher)
        self.assertEqual(
            self.client.post(
                reverse("exams:duplicate", args=[self.exam.slug])
            ).status_code,
            404,
        )
        self.client.force_login(self.student)
        self.assertEqual(
            self.client.post(
                reverse("exams:duplicate", args=[self.exam.slug])
            ).status_code,
            403,
        )
        self.client.logout()
        response = self.client.post(reverse("exams:duplicate", args=[self.exam.slug]))
        self.assertEqual(response.status_code, 302)
        self.assertIn("/login/", response.url)

    def test_duplicate_creates_no_scores_or_notifications(self):
        self.client.force_login(self.teacher)
        self.client.post(reverse("exams:duplicate", args=[self.exam.slug]))
        copy = Exam.objects.exclude(pk=self.exam.pk).get(teacher=self.teacher)
        self.assertFalse(Attempt.objects.filter(exam=copy).exists())
        self.assertFalse(Notification.objects.filter(url__contains=copy.slug).exists())
        self.assertEqual(copy.questions.count(), 1)
