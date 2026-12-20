from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from . import throttle
from .models import LoginAttempt, User


class RegistrationTests(TestCase):
    def test_student_can_register(self):
        response = self.client.post(
            reverse("accounts:register"),
            {
                "full_name": "سارا آزمایشی",
                "email": "new.student@test.local",
                "role": "student",
                "password": "StrongPass1404!",
                "confirm": "StrongPass1404!",
                "terms": "on",
            },
        )
        self.assertEqual(response.status_code, 302)
        user = User.objects.get(email="new.student@test.local")
        self.assertEqual(user.role, User.Role.STUDENT)
        self.assertTrue(self.client.session.get("_auth_user_id"))

    def test_teacher_can_register_and_lands_on_teacher_dashboard(self):
        response = self.client.post(
            reverse("accounts:register"),
            {
                "full_name": "معلم آزمایشی",
                "email": "new.teacher@test.local",
                "role": "teacher",
                "password": "StrongPass1404!",
                "confirm": "StrongPass1404!",
                "terms": "on",
            },
        )
        self.assertRedirects(response, reverse("exams:teacher_dashboard"))
        user = User.objects.get(email="new.teacher@test.local")
        self.assertTrue(user.is_teacher)

    def test_duplicate_email_is_rejected(self):
        User.objects.create_user(
            email="duplicate@test.local",
            password="StrongPass1404!",
            full_name="کاربر موجود",
        )
        response = self.client.post(
            reverse("accounts:register"),
            {
                "full_name": "کاربر تازه",
                "email": "DUPLICATE@test.local",
                "role": "student",
                "password": "StrongPass1404!",
                "confirm": "StrongPass1404!",
                "terms": "on",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(User.objects.filter(email__iexact="duplicate@test.local").count(), 1)


class LoginAndAccessTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.teacher = User.objects.create_user(
            email="login.teacher@test.local",
            password="StrongPass1404!",
            full_name="معلم ورود",
            role=User.Role.TEACHER,
        )
        cls.student = User.objects.create_user(
            email="login.student@test.local",
            password="StrongPass1404!",
            full_name="دانشجوی ورود",
            role=User.Role.STUDENT,
        )

    def test_login_redirects_by_role(self):
        response = self.client.post(
            reverse("accounts:login"),
            {"email": self.student.email, "password": "StrongPass1404!"},
        )
        self.assertRedirects(response, reverse("attempts:student_dashboard"))
        self.client.post(reverse("accounts:logout"))
        response = self.client.post(
            reverse("accounts:login"),
            {"email": self.teacher.email, "password": "StrongPass1404!"},
        )
        self.assertRedirects(response, reverse("exams:teacher_dashboard"))

    def test_wrong_password_shows_form_error(self):
        response = self.client.post(
            reverse("accounts:login"),
            {"email": self.student.email, "password": "wrong-password"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "ایمیل یا رمز عبور نادرست است.")
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_anonymous_users_are_redirected_to_login(self):
        response = self.client.get(reverse("attempts:student_dashboard"))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("accounts:login"), response.url)

    def test_role_isolation(self):
        self.client.force_login(self.student)
        self.assertEqual(
            self.client.get(reverse("exams:teacher_dashboard")).status_code, 403
        )
        self.client.force_login(self.teacher)
        self.assertEqual(
            self.client.get(reverse("attempts:student_dashboard")).status_code, 403
        )

    def test_settings_profile_update(self):
        self.client.force_login(self.student)
        response = self.client.post(
            reverse("accounts:settings"),
            {
                "full_name": "سارا به‌روزشده",
                "email": self.student.email,
                "student_code": "40219999",
                "major": "مهندسی کامپیوتر",
                "city": "تهران",
                "bio": "درباره من",
                "avatar_tone": "teal",
            },
        )
        self.assertRedirects(response, reverse("accounts:settings"))
        self.student.refresh_from_db()
        self.assertEqual(self.student.full_name, "سارا به‌روزشده")
        self.assertEqual(self.student.student_code, "40219999")

    def test_settings_profile_update_with_only_fields_rendered_in_ui(self):
        # The settings page renders full_name, email, student_code, major, city,
        # birth_date and bio (no avatar_tone control) — submitting exactly those
        # fields must succeed.
        self.client.force_login(self.student)
        response = self.client.post(
            reverse("accounts:settings"),
            {
                "action": "profile",
                "full_name": self.student.full_name,
                "email": self.student.email,
                "student_code": "",
                "major": "",
                "city": "شیراز",
                "birth_date": "",
                "bio": "معرفی کوتاه",
                "remove_avatar": "0",
            },
        )
        self.assertRedirects(response, reverse("accounts:settings"))
        self.student.refresh_from_db()
        self.assertEqual(self.student.city, "شیراز")
        self.assertEqual(self.student.bio, "معرفی کوتاه")
        self.assertEqual(self.student.avatar_tone, User.AvatarTone.PRIMARY)

    def test_password_change(self):
        self.client.force_login(self.student)
        response = self.client.post(
            reverse("accounts:settings"),
            {
                "action": "password",
                "old_password": "StrongPass1404!",
                "new_password1": "NewStrongPass1404!",
                "new_password2": "NewStrongPass1404!",
            },
        )
        self.assertRedirects(response, reverse("accounts:settings"))
        self.student.refresh_from_db()
        self.assertTrue(self.student.check_password("NewStrongPass1404!"))
        self.assertIsNotNone(self.student.password_changed_at)


class RoleChoiceTests(TestCase):
    def test_role_is_a_visible_choice_not_a_hidden_field(self):
        response = self.client.get(reverse("accounts:register"))
        self.assertContains(response, 'role="radiogroup"')
        self.assertContains(response, 'type="radio"')
        self.assertContains(response, 'name="role"')
        self.assertContains(response, 'value="teacher"')
        self.assertNotContains(response, 'type="hidden" name="role"')

    def test_unknown_role_is_rejected_instead_of_elevating(self):
        response = self.client.post(
            reverse("accounts:register"),
            {
                "full_name": "نقش نامعتبر",
                "email": "bad.role@test.local",
                "role": "superuser",
                "password": "StrongPass1404!",
                "confirm": "StrongPass1404!",
                "terms": "on",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.filter(email="bad.role@test.local").exists())

    def test_no_role_selected_falls_back_to_the_field_default(self):
        response = self.client.post(
            reverse("accounts:register"),
            {
                "full_name": "بی‌نقش",
                "email": "no.role@test.local",
                "password": "StrongPass1404!",
                "confirm": "StrongPass1404!",
                "terms": "on",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.filter(email="no.role@test.local").exists())


class ThrottleTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.student = User.objects.create_user(
            email="throttle@test.local",
            password="StrongPass1404!",
            full_name="کاربر محدود",
        )

    def _login(self, password="wrong-password"):
        return self.client.post(
            reverse("accounts:login"),
            {"email": self.student.email, "password": password},
        )

    def test_repeated_failures_lock_the_account_attempt(self):
        for _ in range(throttle.MAX_FAILURES):
            self._login()
        response = self._login()
        self.assertContains(response, "متوقف شدید")
        self.assertEqual(
            LoginAttempt.objects.count(), throttle.MAX_FAILURES
        )

    def test_successful_login_clears_the_failure_window(self):
        for _ in range(throttle.MAX_FAILURES - 1):
            self._login()
        response = self.client.post(
            reverse("accounts:login"),
            {"email": self.student.email, "password": "StrongPass1404!"},
        )
        self.assertRedirects(response, reverse("attempts:student_dashboard"))
        self.assertEqual(LoginAttempt.objects.count(), 0)

    def test_old_failures_expire_out_of_the_window(self):
        for _ in range(throttle.MAX_FAILURES):
            self._login()
        LoginAttempt.objects.update(
            created_at=timezone.now() - throttle.WINDOW - timedelta(minutes=1)
        )
        response = self._login()
        self.assertNotContains(response, "متوقف شدید")
        self.assertContains(response, "ایمیل یا رمز عبور نادرست است.")

    def test_password_reset_response_is_identical_for_unknown_email(self):
        known = self.client.post(
            reverse("accounts:password_reset"), {"email": self.student.email}
        )
        unknown = self.client.post(
            reverse("accounts:password_reset"), {"email": "ghost@test.local"}
        )
        self.assertEqual(known.status_code, unknown.status_code)
        self.assertEqual(known.url, unknown.url)


class NotificationSettingsTests(TestCase):
    """The settings page may only offer switches the server actually honours."""

    @classmethod
    def setUpTestData(cls):
        cls.student = User.objects.create_user(
            email="settings.prefs@test.local",
            password="StrongPass1404!",
            full_name="کاربر تنظیمات",
            role=User.Role.STUDENT,
        )

    def test_switches_save_and_unchecked_boxes_store_false(self):
        self.client.force_login(self.student)
        response = self.client.post(
            reverse("accounts:settings"),
            {"action": "notifications", "notify_result": "on"},
        )
        self.assertRedirects(response, reverse("accounts:settings"))
        self.student.refresh_from_db()
        self.assertTrue(self.student.notify_result)
        self.assertFalse(self.student.notify_exam)
        self.assertFalse(self.student.notify_reminder)
        self.assertFalse(self.student.notify_system)

    def test_page_has_no_panels_for_features_that_do_not_exist(self):
        self.client.force_login(self.student)
        page = self.client.get(reverse("accounts:settings"))
        self.assertContains(page, 'name="notify_result"')
        for ghost in (
            "ورود دو مرحله‌ای",
            "نشست‌های فعال",
            "خروجی گرفتن از داده‌ها",
            "data-2fa",
            "data-export-data",
            "data-session-row",
        ):
            self.assertNotContains(page, ghost)

    def test_password_history_line_is_the_real_one(self):
        self.client.force_login(self.student)
        page = self.client.get(reverse("accounts:settings"))
        self.assertNotContains(page, "۲ ماه پیش")
        self.assertContains(page, "از ساخت حساب رمزت را عوض نکرده‌ای")


class NotificationPreferenceTests(TestCase):
    def test_security_notices_ignore_preferences(self):
        user = User.objects.create_user(
            email="quiet@test.local", password="StrongPass1404!", notify_system=False
        )
        self.assertTrue(user.accepts_notification("security"))
        self.assertFalse(user.accepts_notification("system"))
        self.assertTrue(user.accepts_notification("result"))
