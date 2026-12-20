from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from Accounts_Module.models import User
from Attempts_Module.models import Attempt
from Exams_Module.models import Bookmark, Exam

from .models import Notification
from .services import notify, send_deadline_reminders


class NotificationListTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.student = User.objects.create_user(
            email="notif@test.local",
            password="TestPass1404!",
            full_name="دانشجوی اعلانی",
            role=User.Role.STUDENT,
        )

    def _seed(self, count, kind=Notification.Kind.EXAM, days_ago=0, read=False):
        created = Notification.objects.bulk_create(
            [
                Notification(
                    recipient=self.student,
                    kind=kind,
                    title=f"اعلان {index + 1}",
                    is_read=read,
                )
                for index in range(count)
            ]
        )
        moment = timezone.now() - timedelta(days=days_ago)
        Notification.objects.filter(pk__in=[item.pk for item in created]).update(
            created_at=moment
        )
        return created

    def _shown(self, response):
        return sum(len(group["items"]) for group in response.context["groups"])

    def test_list_is_paginated_on_the_server(self):
        self._seed(25)
        self.client.force_login(self.student)
        first = self.client.get(reverse("notifications:list"))
        self.assertEqual(first.context["page_obj"].paginator.count, 25)
        self.assertEqual(self._shown(first), 20)
        self.assertEqual([group["key"] for group in first.context["groups"]], ["today"])
        second = self.client.get(f"{reverse('notifications:list')}?page=2")
        self.assertEqual(self._shown(second), 5)

    def test_items_group_by_jalali_day(self):
        self._seed(1)
        self._seed(1, days_ago=1)
        self._seed(1, days_ago=6)
        self.client.force_login(self.student)
        response = self.client.get(reverse("notifications:list"))
        self.assertEqual(
            [group["key"] for group in response.context["groups"]],
            ["today", "yesterday", "older"],
        )

    def test_read_state_and_category_filter_server_side(self):
        self._seed(3)
        self._seed(2, kind=Notification.Kind.RESULT, read=True)
        self._seed(1, kind=Notification.Kind.SECURITY)
        self.client.force_login(self.student)
        url = reverse("notifications:list")

        unread = self.client.get(f"{url}?state=unread")
        self.assertEqual(unread.context["total"], 4)
        exams = self.client.get(f"{url}?category=exams")
        self.assertEqual(exams.context["total"], 3)
        system = self.client.get(f"{url}?category=system")
        self.assertEqual(system.context["total"], 1)
        results = self.client.get(f"{url}?category=results")
        self.assertEqual(results.context["total"], 2)
        self.assertEqual(results.context["notif_category"], "results")

    def test_other_students_notifications_stay_private(self):
        self._seed(2)
        stranger = User.objects.create_user(
            email="stranger@test.local",
            password="TestPass1404!",
            full_name="دیگری",
            role=User.Role.STUDENT,
        )
        self.client.force_login(stranger)
        response = self.client.get(reverse("notifications:list"))
        self.assertEqual(response.context["total"], 0)
        self.assertContains(response, "اعلانی در این دسته نیست")


class NotificationPreferenceTests(TestCase):
    """The four switches on the settings page have to mean something."""

    SWITCHES = {
        Notification.Kind.RESULT: "notify_result",
        Notification.Kind.EXAM: "notify_exam",
        Notification.Kind.SYSTEM: "notify_system",
        Notification.Kind.REMINDER: "notify_reminder",
    }

    @classmethod
    def setUpTestData(cls):
        cls.student = User.objects.create_user(
            email="prefs@test.local",
            password="TestPass1404!",
            full_name="دانشجوی ترجیح‌دار",
            role=User.Role.STUDENT,
        )

    def test_each_kind_is_blocked_by_its_own_switch_only(self):
        for kind, field in self.SWITCHES.items():
            with self.subTest(kind=kind):
                Notification.objects.all().delete()
                User.objects.filter(pk=self.student.pk).update(
                    **dict.fromkeys(self.SWITCHES.values(), True)
                )
                User.objects.filter(pk=self.student.pk).update(**{field: False})
                self.student.refresh_from_db()
                self.assertIsNone(notify(self.student, "عنوان", kind=kind))
                other = next(item for item in self.SWITCHES if item != kind)
                self.assertIsNotNone(notify(self.student, "عنوان", kind=other))

    def test_security_notices_cannot_be_muted(self):
        User.objects.filter(pk=self.student.pk).update(
            **dict.fromkeys(self.SWITCHES.values(), False)
        )
        self.student.refresh_from_db()
        note = notify(self.student, "ورود ناموفق", kind=Notification.Kind.SECURITY)
        self.assertIsNotNone(note)
        self.assertEqual(Notification.objects.filter(recipient=self.student).count(), 1)


class DeadlineReminderTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.teacher = User.objects.create_user(
            email="remind-teacher@test.local",
            password="TestPass1404!",
            full_name="معلم یادآوری",
            role=User.Role.TEACHER,
        )
        cls.student = User.objects.create_user(
            email="remind-student@test.local",
            password="TestPass1404!",
            full_name="دانشجوی یادآوری",
            role=User.Role.STUDENT,
        )
        cls.exam = Exam.objects.create(
            teacher=cls.teacher,
            slug="closing-soon",
            title="آزمون در شرف بسته‌شدن",
            subject=Exam.Subject.MATH,
            level=Exam.Level.INTERMEDIATE,
            duration_minutes=30,
            status=Exam.Status.PUBLISHED,
            ends_at=timezone.now() + timedelta(hours=6),
        )

    def _bookmark(self):
        Bookmark.objects.create(student=self.student, exam=self.exam)

    def test_waiting_student_is_reminded_once_per_window(self):
        self._bookmark()
        self.assertEqual(send_deadline_reminders(hours=24), 1)
        note = Notification.objects.get(recipient=self.student)
        self.assertEqual(note.kind, Notification.Kind.REMINDER)
        self.assertIn(self.exam.title, note.title)
        self.assertEqual(send_deadline_reminders(hours=24), 0)
        self.assertEqual(Notification.objects.filter(kind="reminder").count(), 1)

    def test_switched_off_reminders_are_not_generated(self):
        self._bookmark()
        self.student.notify_reminder = False
        self.student.save(update_fields=["notify_reminder"])
        self.assertEqual(send_deadline_reminders(hours=24), 0)
        self.assertEqual(Notification.objects.count(), 0)

    def test_students_who_finished_and_distant_exams_are_skipped(self):
        self._bookmark()
        Attempt.objects.create(
            exam=self.exam,
            student=self.student,
            deadline_at=timezone.now(),
            submitted_at=timezone.now(),
            status=Attempt.Status.SUBMITTED,
        )
        far = Exam.objects.create(
            teacher=self.teacher,
            slug="far-away",
            title="آزمون دوردست",
            subject=Exam.Subject.MATH,
            level=Exam.Level.INTRO,
            duration_minutes=30,
            status=Exam.Status.PUBLISHED,
            ends_at=timezone.now() + timedelta(days=9),
        )
        Bookmark.objects.create(student=self.student, exam=far)
        self.assertEqual(send_deadline_reminders(hours=24), 0)
        self.assertEqual(Notification.objects.count(), 0)
