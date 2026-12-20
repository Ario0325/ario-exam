import json
import uuid

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse

from Accounts_Module.models import User
from Attempts_Module.models import Attempt
from Attempts_Module.services import save_answers, start_attempt, submit_attempt
from Classes_Module.models import Classroom, Membership
from Notifications_Module.models import Notification
from Questions_Module.models import Question
from Questions_Module.payloads import build_payload

from .models import Exam, ExtraAttemptGrant
from .selectors import published_exams


def single_question(exam, position=1, points=5):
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
        stem="گزینه‌ی درست کدام است؟",
        points=points,
        position=position,
        payload=payload,
        answer_key=key,
    )


class TeacherFeatureTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.teacher = User.objects.create_user(
            email="tf.teacher@test.local",
            password="TestPass1404!",
            full_name="معلم ویژگی‌ها",
            role=User.Role.TEACHER,
        )
        cls.other_teacher = User.objects.create_user(
            email="tf.other.teacher@test.local",
            password="TestPass1404!",
            full_name="معلم دیگر",
            role=User.Role.TEACHER,
        )
        cls.student = User.objects.create_user(
            email="tf.student@test.local",
            password="TestPass1404!",
            full_name="دانشجوی ویژگی‌ها",
            role=User.Role.STUDENT,
        )
        cls.other_student = User.objects.create_user(
            email="tf.other.student@test.local",
            password="TestPass1404!",
            full_name="دانشجوی دیگر",
            role=User.Role.STUDENT,
        )
        cls.exam = Exam.objects.create(
            teacher=cls.teacher,
            slug="tf-exam",
            title="آزمون ویژگی‌های معلم",
            subject=Exam.Subject.MATH,
            level=Exam.Level.INTERMEDIATE,
            duration_minutes=30,
            attempts_allowed=1,
            status=Exam.Status.PUBLISHED,
        )
        cls.question = single_question(cls.exam)

    def _payload(self, **settings):
        base = {
            "subject": "math",
            "level": "intermediate",
            "duration": 30,
            "attempts": 0,
            "shuffle": False,
            "shuffleOptions": False,
            "showAnswers": True,
            "requireAll": False,
            "description": "",
        }
        base.update(settings)
        return {
            "draft_id": str(uuid.uuid4()),
            "title": "آزمون با تنظیمات تازه",
            "settings": base,
            "questions": [],
        }


class BuilderSettingsTests(TeacherFeatureTests):
    def _save(self, payload):
        return self.client.post(
            reverse("exams:draft_save"),
            data=json.dumps(payload),
            content_type="application/json",
        )

    def test_new_settings_are_persisted(self):
        self.client.force_login(self.teacher)
        response = self._save(
            self._payload(
                passScore=14,
                wrongPenalty=25,
                isPrivate=True,
                accessCode="ab-12cd",
                integrity=True,
            )
        )
        self.assertEqual(response.status_code, 200, response.content)
        data = response.json()
        self.assertTrue(data["ok"])
        exam = Exam.objects.get(pk=data["exam_id"])
        self.assertEqual(exam.pass_percent, 70)
        self.assertEqual(exam.wrong_penalty, 25)
        self.assertTrue(exam.is_private)
        self.assertEqual(exam.access_code, "AB12CD")
        self.assertTrue(exam.integrity_monitor)

    def test_private_exam_without_code_gets_generated_code(self):
        self.client.force_login(self.teacher)
        response = self._save(self._payload(isPrivate=True, accessCode=""))
        exam = Exam.objects.get(pk=response.json()["exam_id"])
        self.assertTrue(exam.is_private)
        self.assertEqual(len(exam.access_code), 6)

    def test_pass_score_is_clamped(self):
        self.client.force_login(self.teacher)
        response = self._save(self._payload(passScore=99))
        exam = Exam.objects.get(pk=response.json()["exam_id"])
        self.assertEqual(exam.pass_percent, 100)
        response = self._save(self._payload(passScore=-5))
        exam = Exam.objects.get(pk=response.json()["exam_id"])
        self.assertEqual(exam.pass_percent, 0)

    def test_public_exam_has_no_private_flags(self):
        self.client.force_login(self.teacher)
        response = self._save(self._payload())
        exam = Exam.objects.get(pk=response.json()["exam_id"])
        self.assertFalse(exam.is_private)
        self.assertFalse(exam.integrity_monitor)
        self.assertEqual(exam.wrong_penalty, 0)


class ExtraAttemptTests(TeacherFeatureTests):
    def test_grant_adds_one_attempt_and_notifies_student(self):
        attempt = start_attempt(self.student, self.exam)
        save_answers(attempt, {self.question.pk: "o1"})
        submit_attempt(attempt)
        with self.assertRaises(ValidationError):
            start_attempt(self.student, self.exam)

        self.client.force_login(self.teacher)
        response = self.client.post(
            reverse("exams:grant_attempt", args=[self.exam.slug, self.student.pk])
        )
        self.assertEqual(response.status_code, 302)
        grant = ExtraAttemptGrant.objects.get(exam=self.exam, student=self.student)
        self.assertEqual(grant.extra_attempts, 1)
        self.assertTrue(
            Notification.objects.filter(
                recipient=self.student, title__contains=self.exam.title
            ).exists()
        )
        self.assertEqual(self.exam.attempts_limit_for(self.student), 2)

        second = start_attempt(self.student, self.exam)
        self.assertEqual(second.attempt_no, 2)
        self.assertTrue(second.is_in_progress)

    def test_grant_twice_accumulates_and_only_owner_can_grant(self):
        self.client.force_login(self.other_teacher)
        forbidden = self.client.post(
            reverse("exams:grant_attempt", args=[self.exam.slug, self.student.pk])
        )
        self.assertEqual(forbidden.status_code, 404)
        self.assertFalse(ExtraAttemptGrant.objects.exists())

        self.client.force_login(self.teacher)
        url = reverse("exams:grant_attempt", args=[self.exam.slug, self.student.pk])
        self.client.post(url)
        self.client.post(url)
        self.assertEqual(ExtraAttemptGrant.objects.get().extra_attempts, 2)
        self.assertEqual(self.exam.attempts_limit_for(self.student), 3)

    def test_grant_notifies_with_code_for_private_exam(self):
        self.exam.is_private = True
        self.exam.access_code = "AB12CD"
        self.exam.save(update_fields=["is_private", "access_code"])
        self.client.force_login(self.teacher)
        self.client.post(
            reverse("exams:grant_attempt", args=[self.exam.slug, self.student.pk])
        )
        notification = Notification.objects.filter(recipient=self.student).latest(
            "created_at"
        )
        self.assertIn("AB12CD", notification.body)


class ExtendDeadlineTests(TeacherFeatureTests):
    def test_extend_pushes_deadline_and_notifies(self):
        attempt = start_attempt(self.student, self.exam)
        old_deadline = attempt.deadline_at
        self.client.force_login(self.teacher)
        response = self.client.post(
            reverse("exams:extend_attempt", args=[attempt.pk]), {"minutes": "15"}
        )
        self.assertEqual(response.status_code, 302)
        attempt.refresh_from_db()
        added = attempt.deadline_at - old_deadline
        self.assertAlmostEqual(added.total_seconds(), 15 * 60, delta=5)
        self.assertTrue(
            Notification.objects.filter(
                recipient=self.student, title__contains="تمدید شد"
            ).exists()
        )

    def test_extend_requires_ownership_and_in_progress_attempt(self):
        attempt = start_attempt(self.student, self.exam)
        url = reverse("exams:extend_attempt", args=[attempt.pk])
        self.client.force_login(self.other_teacher)
        self.assertEqual(self.client.post(url, {"minutes": "10"}).status_code, 404)

        save_answers(attempt, {self.question.pk: "o1"})
        submit_attempt(attempt)
        self.client.force_login(self.teacher)
        response = self.client.post(url, {"minutes": "10"})
        self.assertEqual(response.status_code, 302)
        attempt.refresh_from_db()
        self.assertEqual(attempt.status, Attempt.Status.GRADED)

    def test_blank_minutes_falls_back_to_ten(self):
        attempt = start_attempt(self.student, self.exam)
        old_deadline = attempt.deadline_at
        self.client.force_login(self.teacher)
        self.client.post(
            reverse("exams:extend_attempt", args=[attempt.pk]), {"minutes": "abc"}
        )
        attempt.refresh_from_db()
        self.assertAlmostEqual(
            (attempt.deadline_at - old_deadline).total_seconds(), 10 * 60, delta=5
        )


class PrintAndLiveTests(TeacherFeatureTests):
    def test_print_sheet_includes_answer_key_by_default(self):
        self.client.force_login(self.teacher)
        response = self.client.get(reverse("exams:print", args=[self.exam.slug]))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "exams/print.html")
        self.assertContains(response, self.exam.title)
        self.assertTrue(response.context["include_key"])
        self.assertContains(response, "کلید پاسخ و توضیح")
        self.assertContains(response, "class=\"print-key\"")

    def test_print_sheet_can_omit_answer_key(self):
        self.client.force_login(self.teacher)
        response = self.client.get(
            reverse("exams:print", args=[self.exam.slug]) + "?key=0"
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.context["include_key"])
        self.assertNotContains(response, "کلید پاسخ و توضیح")
        self.assertNotContains(response, "class=\"print-key\"")

    def test_print_sheet_is_teacher_only(self):
        url = reverse("exams:print", args=[self.exam.slug])
        self.client.force_login(self.student)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.client.force_login(self.other_teacher)
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_live_endpoint_reports_active_and_recent_attempts(self):
        attempt = start_attempt(self.student, self.exam)
        save_answers(attempt, {self.question.pk: "o1"})
        self.client.force_login(self.teacher)
        url = reverse("exams:live", args=[self.exam.slug])
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertTrue(data["ok"])
        self.assertEqual(data["in_progress"], 1)
        self.assertEqual(data["total_questions"], 1)
        self.assertEqual(data["active"][0]["name"], self.student.full_name)
        self.assertEqual(data["active"][0]["answered"], 1)
        self.assertEqual(data["recent"], [])

        submit_attempt(attempt)
        data = self.client.get(url).json()
        self.assertEqual(data["in_progress"], 0)
        self.assertEqual(data["submitted"], 1)
        self.assertEqual(data["recent"][0]["name"], self.student.full_name)
        self.assertEqual(data["recent"][0]["percent"], 100.0)

    def test_live_endpoint_is_owner_only(self):
        url = reverse("exams:live", args=[self.exam.slug])
        self.client.force_login(self.student)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.client.force_login(self.other_teacher)
        self.assertEqual(self.client.get(url).status_code, 404)


class PrivateAndClassExamTests(TeacherFeatureTests):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.classroom = Classroom.objects.create(
            teacher=cls.teacher, name="کلاس ریاضی الف"
        )
        Membership.objects.create(classroom=cls.classroom, student=cls.student)
        cls.private_exam = Exam.objects.create(
            teacher=cls.teacher,
            slug="tf-private",
            title="آزمون خصوصی با کد",
            subject=Exam.Subject.MATH,
            level=Exam.Level.INTERMEDIATE,
            duration_minutes=30,
            status=Exam.Status.PUBLISHED,
            is_private=True,
            access_code="AB12CD",
        )
        cls.class_exam = Exam.objects.create(
            teacher=cls.teacher,
            slug="tf-class",
            title="آزمون مخصوص کلاس",
            subject=Exam.Subject.MATH,
            level=Exam.Level.INTERMEDIATE,
            duration_minutes=30,
            status=Exam.Status.PUBLISHED,
        )
        cls.class_exam.classrooms.add(cls.classroom)
        single_question(cls.private_exam)
        single_question(cls.class_exam)

    def test_catalog_hides_private_and_class_exams(self):
        titles = set(published_exams().values_list("slug", flat=True))
        self.assertIn(self.exam.slug, titles)
        self.assertNotIn(self.private_exam.slug, titles)
        self.assertNotIn(self.class_exam.slug, titles)

        self.client.force_login(self.student)
        listing = self.client.get(reverse("exams:list"))
        self.assertContains(listing, self.exam.title)
        self.assertNotContains(listing, self.private_exam.title)
        self.assertNotContains(listing, self.class_exam.title)

    def test_private_exam_requires_the_code(self):
        url = reverse("exams:detail", args=[self.private_exam.slug])
        self.client.force_login(self.student)
        gate = self.client.get(url)
        self.assertEqual(gate.status_code, 200)
        self.assertTemplateUsed(gate, "pages/exam_gate.html")
        self.assertEqual(gate.context["reason"], "code")
        self.assertNotContains(gate, "گزینه‌ی درست کدام است؟")

        wrong = self.client.post(
            reverse("exams:gate", args=[self.private_exam.slug]),
            {"code": "WRONG1", "next": url},
        )
        self.assertEqual(wrong.status_code, 200)
        self.assertContains(wrong, "کد ورود درست نیست")
        self.assertNotIn(
            f"exam_access_{self.private_exam.pk}", self.client.session
        )

        right = self.client.post(
            reverse("exams:gate", args=[self.private_exam.slug]),
            {"code": " ab12cd ", "next": url},
        )
        self.assertRedirects(right, url)
        self.assertTrue(self.client.session.get(f"exam_access_{self.private_exam.pk}"))
        detail = self.client.get(url)
        self.assertEqual(detail.status_code, 200)
        self.assertTemplateUsed(detail, "pages/exam_detail.html")
        self.assertContains(detail, self.private_exam.title)

    def test_gate_ignores_unsafe_next_url(self):
        response = self.client.post(
            reverse("exams:gate", args=[self.private_exam.slug]),
            {"code": "AB12CD", "next": "https://evil.example/steal"},
        )
        self.assertRedirects(
            response, reverse("exams:detail", args=[self.private_exam.slug])
        )

    def test_teacher_owner_never_meets_the_gate(self):
        self.client.force_login(self.teacher)
        for exam in (self.private_exam, self.class_exam):
            response = self.client.get(reverse("exams:detail", args=[exam.slug]))
            self.assertEqual(response.status_code, 200)
            self.assertTemplateUsed(response, "pages/exam_detail.html")

    def test_class_exam_only_for_members(self):
        url = reverse("exams:detail", args=[self.class_exam.slug])
        self.client.force_login(self.other_student)
        gate = self.client.get(url)
        self.assertEqual(gate.status_code, 403)
        self.assertTemplateUsed(gate, "pages/exam_gate.html")
        self.assertEqual(gate.context["reason"], "class")

        self.client.force_login(self.student)
        detail = self.client.get(url)
        self.assertEqual(detail.status_code, 200)
        self.assertTemplateUsed(detail, "pages/exam_detail.html")

    def test_take_view_blocks_students_without_access(self):
        self.client.force_login(self.other_student)
        take = self.client.get(reverse("attempts:take", args=[self.class_exam.slug]))
        self.assertRedirects(
            take,
            reverse("exams:detail", args=[self.class_exam.slug]),
            target_status_code=403,
        )
        self.assertEqual(Attempt.objects.count(), 0)

    def test_manage_class_assign_and_remove(self):
        self.client.force_login(self.teacher)
        assign = reverse("exams:class_assign", args=[self.exam.slug])
        response = self.client.post(assign, {"classroom": self.classroom.pk})
        self.assertEqual(response.status_code, 302)
        self.assertTrue(self.exam.classrooms.filter(pk=self.classroom.pk).exists())
        self.assertTrue(
            Notification.objects.filter(
                recipient=self.student, title__contains="آزمون تازه در کلاس"
            ).exists()
        )
        self.exam.refresh_from_db()
        self.assertTrue(self.exam.is_class_only)

        remove = reverse(
            "exams:class_remove", args=[self.exam.slug, self.classroom.pk]
        )
        self.client.post(remove)
        self.assertFalse(self.exam.classrooms.filter(pk=self.classroom.pk).exists())

    def test_assign_rejects_other_teachers_class(self):
        foreign = Classroom.objects.create(teacher=self.other_teacher, name="کلاس دیگر")
        self.client.force_login(self.teacher)
        response = self.client.post(
            reverse("exams:class_assign", args=[self.exam.slug]),
            {"classroom": foreign.pk},
        )
        self.assertEqual(response.status_code, 404)
        self.assertFalse(self.exam.classrooms.exists())
