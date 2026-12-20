from django.test import TestCase
from django.urls import reverse

from Accounts_Module.models import User
from Attempts_Module.services import save_answers, start_attempt, submit_attempt
from Exams_Module.models import Exam
from Notifications_Module.models import Notification
from Questions_Module.models import Question
from Questions_Module.payloads import build_payload

from .models import Classroom, Membership


def single_question(exam, position=1, points=10):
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


class ClassTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.teacher = User.objects.create_user(
            email="cls.teacher@test.local",
            password="TestPass1404!",
            full_name="معلم کلاس",
            role=User.Role.TEACHER,
        )
        cls.other_teacher = User.objects.create_user(
            email="cls.other.teacher@test.local",
            password="TestPass1404!",
            full_name="معلم دیگر",
            role=User.Role.TEACHER,
        )
        cls.student = User.objects.create_user(
            email="cls.student@test.local",
            password="TestPass1404!",
            full_name="دانشجوی کلاس",
            role=User.Role.STUDENT,
        )
        cls.other_student = User.objects.create_user(
            email="cls.other.student@test.local",
            password="TestPass1404!",
            full_name="دانشجوی بیرون کلاس",
            role=User.Role.STUDENT,
        )
        cls.exam = Exam.objects.create(
            teacher=cls.teacher,
            slug="cls-exam",
            title="آزمون کلاسی",
            subject=Exam.Subject.MATH,
            level=Exam.Level.INTERMEDIATE,
            duration_minutes=30,
            status=Exam.Status.PUBLISHED,
        )
        cls.question = single_question(cls.exam)

    def _make_class(self, name="کلاس ریاضی الف"):
        return Classroom.objects.create(teacher=self.teacher, name=name)

    def test_teacher_creates_class_with_generated_code(self):
        self.client.force_login(self.teacher)
        response = self.client.post(
            reverse("classes:create"),
            {"name": "کلاس فیزیک ب", "description": "گروه آزمایشگاهی"},
        )
        classroom = Classroom.objects.get(name="کلاس فیزیک ب")
        self.assertRedirects(response, reverse("classes:detail", args=[classroom.pk]))
        self.assertEqual(len(classroom.code), 6)
        self.assertEqual(classroom.code, classroom.code.upper())
        self.assertEqual(classroom.description, "گروه آزمایشگاهی")

        listing = self.client.get(reverse("classes:teacher_list"))
        self.assertEqual(listing.status_code, 200)
        self.assertContains(listing, "کلاس فیزیک ب")
        self.assertContains(listing, classroom.code)

        detail = self.client.get(reverse("classes:detail", args=[classroom.pk]))
        self.assertEqual(detail.status_code, 200)
        self.assertTemplateUsed(detail, "classes/detail.html")
        self.assertContains(detail, "اعضا و گزارش عملکرد")

    def test_create_rejects_blank_name(self):
        self.client.force_login(self.teacher)
        response = self.client.post(reverse("classes:create"), {"name": " "})
        self.assertRedirects(response, reverse("classes:teacher_list"))
        self.assertFalse(Classroom.objects.exists())

    def test_role_gates(self):
        self.client.force_login(self.student)
        self.assertEqual(
            self.client.get(reverse("classes:teacher_list")).status_code, 403
        )
        self.client.force_login(self.teacher)
        self.assertEqual(self.client.get(reverse("classes:join")).status_code, 403)
        self.client.logout()
        response = self.client.get(reverse("classes:teacher_list"))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("accounts:login"), response["Location"])

    def test_student_joins_with_lowercase_code(self):
        classroom = self._make_class()
        self.client.force_login(self.student)
        page = self.client.get(reverse("classes:join"))
        self.assertEqual(page.status_code, 200)
        self.assertTemplateUsed(page, "classes/join.html")

        response = self.client.post(
            reverse("classes:join"), {"code": classroom.code.lower()}
        )
        self.assertRedirects(response, reverse("classes:detail", args=[classroom.pk]))
        self.assertTrue(
            Membership.objects.filter(
                classroom=classroom, student=self.student
            ).exists()
        )
        self.assertTrue(
            Notification.objects.filter(
                recipient=self.teacher, title__contains="عضو تازه"
            ).exists()
        )

        again = self.client.post(
            reverse("classes:join"), {"code": classroom.code}
        )
        self.assertRedirects(again, reverse("classes:detail", args=[classroom.pk]))
        self.assertEqual(Membership.objects.filter(classroom=classroom).count(), 1)

    def test_join_with_unknown_code_shows_error(self):
        self._make_class()
        self.client.force_login(self.student)
        response = self.client.post(reverse("classes:join"), {"code": "NOPE99"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "پیدا نشد")
        self.assertFalse(Membership.objects.exists())

    def test_join_honours_safe_next_only(self):
        classroom = self._make_class()
        target = reverse("exams:detail", args=[self.exam.slug])
        self.client.force_login(self.student)
        response = self.client.post(
            reverse("classes:join"), {"code": classroom.code, "next": target}
        )
        self.assertRedirects(response, target)

        Membership.objects.all().delete()
        evil = self.client.post(
            reverse("classes:join"),
            {"code": classroom.code, "next": "https://evil.example/"},
        )
        self.assertRedirects(evil, reverse("classes:detail", args=[classroom.pk]))

    def test_detail_permissions(self):
        classroom = self._make_class()
        url = reverse("classes:detail", args=[classroom.pk])
        self.client.force_login(self.other_student)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.client.force_login(self.other_teacher)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.client.force_login(self.student)
        self.assertEqual(self.client.get(url).status_code, 403)

        Membership.objects.create(classroom=classroom, student=self.student)
        self.assertEqual(self.client.get(url).status_code, 200)
        self.client.force_login(self.teacher)
        self.assertEqual(self.client.get(url).status_code, 200)

    def test_assign_exam_to_class_notifies_and_shows_on_student_pages(self):
        classroom = self._make_class()
        Membership.objects.create(classroom=classroom, student=self.student)
        self.client.force_login(self.teacher)
        response = self.client.post(
            reverse("classes:assign_exam", args=[classroom.pk]),
            {"exam": self.exam.pk},
        )
        self.assertRedirects(response, reverse("classes:detail", args=[classroom.pk]))
        self.assertTrue(self.exam.classrooms.filter(pk=classroom.pk).exists())
        self.assertTrue(
            Notification.objects.filter(
                recipient=self.student, title__contains="آزمون تازه در کلاس"
            ).exists()
        )

        detail = self.client.get(reverse("classes:detail", args=[classroom.pk]))
        self.assertEqual(detail.context["exam_stats"][0]["exam"], self.exam)
        self.assertEqual(detail.context["member_count"], 1)

        self.client.force_login(self.student)
        student_view = self.client.get(reverse("classes:detail", args=[classroom.pk]))
        self.assertContains(student_view, self.exam.title)
        self.assertEqual(student_view.context["exam_rows"][0]["exam"], self.exam)

        dashboard = self.client.get(reverse("attempts:student_dashboard"))
        self.assertContains(dashboard, self.exam.title)
        self.assertEqual(len(dashboard.context["my_classes"]), 1)

        catalog = self.client.get(reverse("exams:list"))
        self.assertNotContains(catalog, self.exam.title)

    def test_unassign_and_archive(self):
        classroom = self._make_class()
        self.exam.classrooms.add(classroom)
        self.client.force_login(self.teacher)
        self.client.post(
            reverse("classes:unassign_exam", args=[classroom.pk, self.exam.pk])
        )
        self.assertFalse(self.exam.classrooms.exists())

        self.client.post(reverse("classes:archive", args=[classroom.pk]))
        classroom.refresh_from_db()
        self.assertTrue(classroom.is_archived)
        self.client.post(reverse("classes:archive", args=[classroom.pk]))
        classroom.refresh_from_db()
        self.assertFalse(classroom.is_archived)

    def test_remove_member_notifies_and_revokes_access(self):
        classroom = self._make_class()
        Membership.objects.create(classroom=classroom, student=self.student)
        self.exam.classrooms.add(classroom)
        self.client.force_login(self.teacher)
        response = self.client.post(
            reverse("classes:remove_member", args=[classroom.pk, self.student.pk])
        )
        self.assertRedirects(response, reverse("classes:detail", args=[classroom.pk]))
        self.assertFalse(Membership.objects.exists())
        self.assertTrue(
            Notification.objects.filter(
                recipient=self.student, title__contains="حذف شدی"
            ).exists()
        )
        self.client.force_login(self.student)
        self.assertEqual(
            self.client.get(
                reverse("exams:detail", args=[self.exam.slug])
            ).status_code,
            403,
        )

    def test_announce_sends_notifications_to_members(self):
        classroom = self._make_class()
        Membership.objects.create(classroom=classroom, student=self.student)
        self.client.force_login(self.teacher)
        url = reverse("classes:announce", args=[classroom.pk])
        self.client.post(url, {"message": "آزمون فصل دو پنج‌شنبه برگزار می‌شود."})
        note = Notification.objects.filter(recipient=self.student).latest("created_at")
        self.assertIn("آزمون فصل دو", note.body)
        self.assertIn(classroom.name, note.title)

        Notification.objects.all().delete()
        self.client.post(url, {"message": " "})
        self.assertFalse(Notification.objects.exists())

    def test_other_teacher_cannot_manage_the_class(self):
        classroom = self._make_class()
        Membership.objects.create(classroom=classroom, student=self.student)
        self.client.force_login(self.other_teacher)
        urls = [
            (reverse("classes:archive", args=[classroom.pk]), {}),
            (
                reverse("classes:remove_member", args=[classroom.pk, self.student.pk]),
                {},
            ),
            (reverse("classes:announce", args=[classroom.pk]), {"message": "سلام"}),
            (reverse("classes:assign_exam", args=[classroom.pk]), {"exam": self.exam.pk}),
        ]
        for url, data in urls:
            self.assertEqual(self.client.post(url, data).status_code, 403, url)
        self.assertTrue(Membership.objects.exists())
        self.assertFalse(self.exam.classrooms.exists())

    def test_class_performance_report_counts_member_attempts(self):
        classroom = self._make_class()
        Membership.objects.create(classroom=classroom, student=self.student)
        self.exam.classrooms.add(classroom)
        attempt = start_attempt(self.student, self.exam)
        save_answers(attempt, {self.question.pk: "o1"})
        submit_attempt(attempt)

        self.client.force_login(self.teacher)
        detail = self.client.get(reverse("classes:detail", args=[classroom.pk]))
        self.assertEqual(detail.context["overall_average"], 100.0)
        self.assertEqual(detail.context["overall_pass_rate"], 100)
        self.assertEqual(detail.context["attempt_total"], 1)
        exam_row = detail.context["exam_stats"][0]
        self.assertEqual(exam_row["participants"], 1)
        self.assertEqual(exam_row["pass_rate"], 100)
        member = detail.context["member_rows"][0]
        self.assertEqual(member["attempts"], 1)
        self.assertEqual(member["passed"], 1)
        self.assertIsNotNone(member["last_active"])

    def test_dashboard_without_classes_prompts_to_join(self):
        self.client.force_login(self.student)
        response = self.client.get(reverse("attempts:student_dashboard"))
        self.assertContains(response, "هنوز عضو کلاسی نیستی")
        self.assertContains(response, reverse("classes:join"))
