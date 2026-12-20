"""Regression tests for the custom Ario admin theme (templates + shell)."""

from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.contrib import admin
from django.contrib.admin.models import LogEntry
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from Accounts_Module.models import User
from Attempts_Module.models import Attempt
from Core_Module.admin import OVERRIDDEN_ADMIN_TEMPLATES
from Core_Module.templatetags.admin_ui import (
    admin_app_icon,
    admin_model_count,
    admin_model_icon,
    admin_model_tone,
)
from Exams_Module.models import Exam

TEMPLATES_DIR = Path(settings.BASE_DIR) / "templates"


class AdminBrandingTests(TestCase):
    def test_site_branding_is_persian(self):
        self.assertEqual(admin.site.site_header, "پنل مدیریت آریو")
        self.assertEqual(admin.site.site_title, "پنل مدیریت آریو")
        self.assertEqual(admin.site.empty_value_display, "—")

    def test_every_overridden_admin_template_exists(self):
        missing = [name for name in OVERRIDDEN_ADMIN_TEMPLATES if not (TEMPLATES_DIR / name).is_file()]
        self.assertEqual(missing, [])

    def test_theme_assets_exist(self):
        for relative in ("admin/css/ario-admin.css", "admin/js/ario-admin.js"):
            self.assertTrue((Path(settings.BASE_DIR) / "static" / relative).is_file(), relative)


class AdminLoginPageTests(TestCase):
    def test_login_page_uses_custom_design(self):
        response = self.client.get("/admin/login/")
        self.assertEqual(response.status_code, 200)
        html = response.content.decode("utf-8")
        self.assertIn("adm-login", html)
        self.assertIn("ورود به پنل مدیریت", html)
        self.assertIn("ario-admin.css", html)
        # none of Django's stock admin chrome should leak through
        self.assertNotIn('id="site-name"', html)
        self.assertNotIn("Django administration", html)

    def test_student_cannot_reach_admin_index(self):
        User.objects.create_user(email="s@example.com", password="StrongPass1404!", full_name="دانشجو")
        self.client.login(username="s@example.com", password="StrongPass1404!")
        response = self.client.get("/admin/")
        self.assertEqual(response.status_code, 302)
        self.assertIn("/admin/login/", response["Location"])


class AdminShellTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin_user = User.objects.create_superuser(
            email="root@example.com", password="StrongPass1404!", full_name="مدیر سیستم"
        )
        cls.teacher = User.objects.create_user(
            email="t@example.com", password="StrongPass1404!", full_name="معلم نمونه", role="teacher"
        )
        cls.exam = Exam.objects.create(
            teacher=cls.teacher, title="آزمون نمونهٔ ادمین", slug="exam-admin-sample", duration_minutes=30
        )
        cls.attempt = Attempt.objects.create(
            exam=cls.exam,
            student=cls.teacher,
            attempt_no=1,
            deadline_at=timezone.now() + timedelta(hours=1),
        )

    def setUp(self):
        self.client.force_login(self.admin_user)

    def test_dashboard_renders_custom_shell_and_stats(self):
        response = self.client.get(reverse("admin:index"))
        self.assertEqual(response.status_code, 200)
        html = response.content.decode("utf-8")
        for marker in ("adm-shell", "admin-sidebar", "adm-hero", "adm-stats", "adm-apps", "ario-admin.js"):
            self.assertIn(marker, html)
        self.assertIn("دانشجویان", html)
        self.assertIn("بخش‌های مدیریت", html)
        self.assertNotIn("nav-sidebar", html)

    def test_changelist_keeps_hooks_and_uses_custom_toolbar(self):
        response = self.client.get(reverse("admin:Exams_Module_exam_changelist"))
        self.assertEqual(response.status_code, 200)
        html = response.content.decode("utf-8")
        for marker in ('id="changelist"', 'id="changelist-form"', 'id="result_list"', 'id="searchbar"', "adm-filters"):
            self.assertIn(marker, html)
        self.assertIn("adm-btn--primary", html)
        self.assertIn("آزمون نمونهٔ ادمین", html)

    def test_changelist_search_and_filters_still_work(self):
        response = self.client.get(reverse("admin:Exams_Module_exam_changelist"), {"q": "نمونهٔ ادمین"})
        self.assertContains(response, "آزمون نمونهٔ ادمین")
        self.assertEqual(response.context["cl"].result_count, 1)

    def test_change_form_renders_custom_submit_row(self):
        url = reverse("admin:Exams_Module_exam_change", args=[self.exam.pk])
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        html = response.content.decode("utf-8")
        self.assertIn('class="adm-form"', html)
        self.assertIn('name="_save"', html)
        self.assertIn("ذخیره و افزودن دیگری", html)
        self.assertIn("deletelink", html)

    def test_attempt_change_form_shows_readonly_answers_inline(self):
        url = reverse("admin:Attempts_Module_attempt_change", args=[self.attempt.pk])
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        html = response.content.decode("utf-8")
        self.assertIn("inline-group", html)
        self.assertNotIn("add-row", html)
        self.assertNotIn('name="answers-0-response"', html)

    def test_history_and_delete_confirmation_render(self):
        history = self.client.get(reverse("admin:Exams_Module_exam_history", args=[self.exam.pk]))
        self.assertEqual(history.status_code, 200)
        self.assertIn("adm-history", history.content.decode("utf-8"))
        delete = self.client.get(reverse("admin:Exams_Module_exam_delete", args=[self.exam.pk]))
        self.assertEqual(delete.status_code, 200)
        html = delete.content.decode("utf-8")
        self.assertIn("adm-confirm", html)
        self.assertIn("بله، حذف کن", html)

    def test_admin_can_add_user_through_custom_form(self):
        url = reverse("admin:Accounts_Module_user_add")
        response = self.client.post(
            url,
            {
                "email": "added.by.admin@example.com",
                "full_name": "کاربر ساخته‌شده در ادمین",
                "role": "student",
                "password1": "AdminAdded1404!",
                "password2": "AdminAdded1404!",
            },
        )
        self.assertEqual(response.status_code, 302)
        user = User.objects.get(email="added.by.admin@example.com")
        self.assertTrue(user.check_password("AdminAdded1404!"))
        self.assertTrue(
            LogEntry.objects.filter(user=self.admin_user, object_id=str(user.pk)).exists()
        )

    def test_app_index_page_renders_models(self):
        response = self.client.get("/admin/Exams_Module/")
        self.assertEqual(response.status_code, 200)
        html = response.content.decode("utf-8")
        self.assertIn("adm-apps__grid--single", html)
        self.assertIn("آزمون‌ها", html)

    def test_popup_mode_renders_without_shell(self):
        url = reverse("admin:Exams_Module_exam_change", args=[self.exam.pk]) + "?_popup=1"
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        html = response.content.decode("utf-8")
        self.assertIn("adm--popup", html)
        self.assertNotIn("admin-sidebar", html)


class AdminTemplateTagTests(TestCase):
    def test_model_icons_and_tones_have_defaults(self):
        self.assertEqual(admin_model_icon("User"), "i-users")
        self.assertEqual(admin_model_icon("SomethingUnknown"), "i-grid")
        self.assertEqual(admin_model_tone("Exam"), "violet")
        self.assertEqual(admin_model_tone("SomethingUnknown"), "slate")
        self.assertEqual(admin_app_icon("Exams_Module"), "i-clipboard")

    def test_model_count_returns_number_or_none(self):
        Exam.objects.create(
            teacher=User.objects.create_user(
                email="c@example.com", password="StrongPass1404!", full_name="شمارنده"
            ),
            title="شمارش",
            slug="count-exam",
        )
        self.assertEqual(admin_model_count({}, "Exams_Module", "Exam"), 1)
        self.assertIsNone(admin_model_count({}, "Exams_Module", "NoSuchModel"))
