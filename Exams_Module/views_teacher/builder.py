"""Exam builder: create, edit, autosave drafts, publish, duplicate, archive and delete."""

import json
import uuid

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import F
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.utils import timezone
from django.views import View
from django.views.generic import TemplateView

from Accounts_Module.models import User
from Attempts_Module.models import Attempt
from Classes_Module.models import Membership
from Core_Module.mixins import TeacherRequiredMixin
from Core_Module.templatetags.ario import fa_digits
from Exams_Module.models import Bookmark, Exam, new_access_code
from Notifications_Module.models import Notification
from Notifications_Module.services import notify
from Questions_Module.models import Question

from .common import (
    PUBLISH_AUDIENCE_LIMIT,
    UNTITLED_STEM,
    _as_int,
    _clean_access_code,
    _clean_text,
    _exam_payload,
    _owned_exam,
    _parse_jalali,
    _pass_percent_from_settings,
    _planned_questions,
    _question_signature,
    _signature,
)


class BuilderNewView(TeacherRequiredMixin, TemplateView):
    template_name = "exams/builder.html"

    def get(self, request, *args, **kwargs):
        token = request.GET.get("draft")
        try:
            self.draft_id = uuid.UUID(token) if token else uuid.uuid4()
        except ValueError:
            return redirect("exams:builder_new")
        existing = Exam.objects.filter(teacher=request.user, draft_id=self.draft_id).first()
        if existing is not None:
            return redirect("exams:builder_edit", slug=existing.slug)
        return super().get(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(
            {
                "exam": None,
                "builder_data": {
                    "exam_id": None,
                    "revision": 0,
                    "draft_id": str(self.draft_id),
                    "title": "",
                    "published": False,
                    "settings": {
                        "subject": "math",
                        "level": "intermediate",
                        "duration": 45,
                        "attempts": "1",
                        "shuffle": False,
                        "shuffleOptions": False,
                        "showAnswers": True,
                        "requireAll": False,
                        "description": "",
                        "passScore": 10,
                        "wrongPenalty": 0,
                        "isPrivate": False,
                        "accessCode": "",
                        "integrity": False,
                    },
                    "questions": [],
                },
                "save_url": reverse("exams:draft_save"),
                "publish_url": "",
                "public_url": "",
                "subjects": Exam.Subject.choices,
                "levels": Exam.Level.choices,
                "question_types": Question.Type.choices,
                "meta": {
                    "title": "آزمون‌ساز | آریو",
                    "description": "ساخت آزمون با ده نوع سؤال.",
                    "robots": "noindex, nofollow",
                },
            }
        )
        return context


class BuilderEditView(TeacherRequiredMixin, TemplateView):
    template_name = "exams/builder.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        exam = _owned_exam(self.request.user, self.kwargs["slug"])
        context.update(
            {
                "exam": exam,
                "builder_data": _exam_payload(exam),
                "save_url": reverse("exams:draft_save"),
                "publish_url": reverse(
                    "exams:publish", kwargs={"slug": exam.slug}
                ),
                "public_url": (
                    exam.get_absolute_url()
                    if exam.status == Exam.Status.PUBLISHED
                    else ""
                ),
                "subjects": Exam.Subject.choices,
                "levels": Exam.Level.choices,
                "question_types": Question.Type.choices,
                "meta": {
                    "title": f"ویرایش {exam.title} | آریو",
                    "description": "ویرایش آزمون و سؤال‌ها.",
                    "robots": "noindex, nofollow",
                },
            }
        )
        return context


class DraftSaveView(TeacherRequiredMixin, View):
    def post(self, request):
        try:
            payload = json.loads(request.body or "{}")
        except json.JSONDecodeError:
            return JsonResponse({"ok": False, "error": "داده‌ی نامعتبر."}, status=400)
        if not isinstance(payload, dict):
            return JsonResponse({"ok": False, "error": "داده‌ی نامعتبر."}, status=400)

        exam = None
        raw_exam_id = payload.get("exam_id")
        if raw_exam_id not in (None, "", 0):
            if isinstance(raw_exam_id, bool):
                return JsonResponse(
                    {"ok": False, "error": "شناسهٔ آزمون معتبر نیست."}, status=400
                )
            try:
                exam_id = int(raw_exam_id)
            except (TypeError, ValueError):
                return JsonResponse(
                    {"ok": False, "error": "شناسهٔ آزمون معتبر نیست."}, status=400
                )
            exam = get_object_or_404(Exam, pk=exam_id, teacher=request.user)
            revision = payload.get("revision")
            if type(revision) is not int or revision < 0:
                return JsonResponse(
                    {"ok": False, "error": "نسخهٔ پیش‌نویس معتبر نیست؛ صفحه را دوباره باز کنید."},
                    status=400,
                )
        else:
            try:
                token = payload.get("draft_id")
                if not isinstance(token, str):
                    raise ValueError
                draft_id = uuid.UUID(token)
            except ValueError:
                return JsonResponse(
                    {"ok": False, "error": "شناسهٔ پیش‌نویس معتبر نیست؛ صفحه را دوباره باز کنید."},
                    status=400,
                )

        title = (_clean_text(payload.get("title")) or "آزمون بدون عنوان")[:180]
        settings = payload.get("settings") or {}
        if not isinstance(settings, dict):
            return JsonResponse({"ok": False, "error": "تنظیمات آزمون معتبر نیست."}, status=400)
        duration = _as_int(settings.get("duration"), 45, 5, 300)
        attempts = _as_int(settings.get("attempts"), 0, 0, 20)
        if settings.get("subject") not in Exam.Subject.values:
            settings["subject"] = Exam.Subject.MATH
        if settings.get("level") not in Exam.Level.values:
            settings["level"] = Exam.Level.INTERMEDIATE

        questions = payload.get("questions") or []
        if not isinstance(questions, list):
            return JsonResponse({"ok": False, "error": "سؤال‌ها معتبر نیستند."}, status=400)

        try:
            with transaction.atomic():
                if exam is not None:
                    updated = Exam.objects.filter(pk=exam.pk, revision=revision).update(
                        revision=F("revision") + 1
                    )
                    exam.refresh_from_db()
                    if not updated:
                        return JsonResponse(
                            {"ok": False, "revision": exam.revision,
                             "error": "نسخهٔ جدیدتری از آزمون ذخیره شده است؛ تغییرات این تب ارسال نشد. پیش از ادامه، نسخهٔ جدید را بررسی کنید."},
                            status=409,
                        )
                planned, skipped = _planned_questions(questions, draft=True)
                starts_at = _parse_jalali(settings.get("startsAt"))
                ends_at = _parse_jalali(settings.get("endsAt"))
                if starts_at and ends_at and ends_at <= starts_at:
                    raise ValidationError(
                        "مهلت پایان باید بعد از زمان شروع آزمون باشد."
                    )

                if exam is None:
                    Exam.objects.filter(teacher=request.user, draft_id=draft_id).update(
                        revision=F("revision")
                    )
                    exam, created = Exam.objects.get_or_create(
                        teacher=request.user,
                        draft_id=draft_id,
                        defaults={"slug": "", "title": title, "revision": 1},
                    )
                    if not created:
                        return JsonResponse(
                            {"ok": False, "exam_id": exam.pk, "revision": exam.revision,
                             "edit_url": reverse("exams:builder_edit", kwargs={"slug": exam.slug}),
                             "error": "این پیش‌نویس قبلاً ساخته شده است؛ صفحه را دوباره باز کنید تا نسخهٔ ذخیره‌شده را بررسی کنید."},
                            status=409,
                        )
                exam.title = title
                exam.description = _clean_text(settings.get("description"))
                exam.subject = settings["subject"]
                exam.level = settings["level"]
                exam.duration_minutes = duration
                exam.attempts_allowed = attempts
                exam.shuffle_questions = bool(settings.get("shuffle"))
                exam.shuffle_options = bool(settings.get("shuffleOptions"))
                exam.show_answers = bool(settings.get("showAnswers", True))
                exam.require_all = bool(settings.get("requireAll"))
                exam.starts_at = starts_at
                exam.ends_at = ends_at
                exam.pass_percent = _pass_percent_from_settings(settings)
                exam.wrong_penalty = _as_int(settings.get("wrongPenalty"), 0, 0, 100)
                exam.integrity_monitor = bool(settings.get("integrity"))
                exam.is_private = bool(settings.get("isPrivate"))
                code = _clean_access_code(settings.get("accessCode"))
                if exam.is_private and not code:
                    code = exam.access_code or new_access_code()
                exam.access_code = code
                exam.full_clean(exclude=["slug", "published_at"])
                exam.save()

                stored = {
                    question.client_id: question
                    for question in exam.questions.order_by("position", "id")
                }
                has_attempts = exam.has_attempts
                if has_attempts and [raw.get("id") for raw in questions] != list(stored):
                    raise ValidationError(
                        "پس از شروع اولین تلاش، افزودن، حذف و جابه‌جایی سؤال‌ها قفل است؛ "
                        "برای تغییر ساختار، آزمون تازه بسازید."
                    )
                for item in planned:
                    question = stored.get(item["client_id"])
                    if question is None or not has_attempts:
                        continue
                    if _question_signature(question) != _signature(
                        item["type"],
                        item["stem"],
                        item["topic"],
                        item["points"],
                        item["payload"],
                        item["answer_key"],
                        item["explanation"],
                    ):
                        raise ValidationError(
                            f"آزمونِ سؤال «{item['stem'][:60]}» تلاش ثبت‌شده دارد و برای حفظ "
                            "کارنامه‌ها متن، نوع، کلید و امتیازش قفل است. اگر لازم دارید "
                            "آن را عوض کنید، آزمون تازه بسازید."
                        )

                for item in planned:
                    question = stored.pop(item["client_id"], None) or Question(
                        exam=exam, client_id=item["client_id"]
                    )
                    question.type = item["type"]
                    question.stem = item["stem"]
                    question.topic = item["topic"]
                    question.points = item["points"]
                    question.position = item["position"]
                    question.payload = item["payload"]
                    question.answer_key = item["answer_key"]
                    question.explanation = item["explanation"]
                    question.save()

                for client_id, removed in list(stored.items()):
                    if client_id in skipped:
                        # Still being typed — keep the last complete version.
                        continue
                    if removed.answers.exists():
                        raise ValidationError(
                            f"سؤال «{removed.stem[:60]}» پاسخ ثبت‌شده دارد و حذف آن ممکن نیست؛ "
                            "برای حفظ کارنامه‌ها، آزمون جدید بسازید."
                        )
                    removed.delete()
        except ValidationError as error:
            message = error.messages[0] if error.messages else str(error)
            return JsonResponse({"ok": False, "error": message}, status=400)

        return JsonResponse(
            {
                "ok": True,
                "exam_id": exam.pk,
                "revision": exam.revision,
                "title": exam.title,
                "question_count": exam.questions.count(),
                "total_points": exam.total_points,
                "incomplete": len(skipped),
                "edit_url": reverse("exams:builder_edit", kwargs={"slug": exam.slug}),
                "manage_url": reverse("exams:manage", kwargs={"slug": exam.slug}),
                "publish_url": reverse("exams:publish", kwargs={"slug": exam.slug}),
                "public_url": (
                    exam.get_absolute_url()
                    if exam.status == Exam.Status.PUBLISHED
                    else ""
                ),
            }
        )


class PublishExamView(TeacherRequiredMixin, View):
    def post(self, request, slug):
        exam = _owned_exam(request.user, slug)
        if exam.is_archived:
            return JsonResponse(
                {
                    "ok": False,
                    "error": "این آزمون در بایگانی است؛ برای انتشار اول آن را بازگردانی کن.",
                },
                status=400,
            )
        if not exam.questions.exists():
            return JsonResponse(
                {"ok": False, "error": "برای انتشار، حداقل یک سؤال لازم است."}, status=400
            )
        untitled = sum(
            1
            for question in exam.questions.only("stem")
            if question.stem.strip() in ("", UNTITLED_STEM)
        )
        if untitled:
            # A draft may keep a half-typed question, but a student page must
            # never open with an exam that has no question text.
            return JsonResponse(
                {
                    "ok": False,
                    "error": "برای انتشار متن همه‌ی سؤال‌ها را کامل کن؛ "
                    f"{fa_digits(untitled)} سؤال بدون متن است.",
                },
                status=400,
            )
        was_published = exam.status == Exam.Status.PUBLISHED
        exam.status = Exam.Status.PUBLISHED
        exam.published_at = exam.published_at or timezone.now()
        exam.save(update_fields=["status", "published_at", "updated_at"])
        if not was_published:
            self._announce(exam)
        return JsonResponse(
            {
                "ok": True,
                "message": "آزمون منتشر شد و لینک آن فعال است.",
                "manage_url": reverse("exams:manage", kwargs={"slug": exam.slug}),
                "public_url": exam.get_absolute_url(),
            }
        )

    @staticmethod
    def _announce(exam):
        """Tell the students already waiting for this exam that it is open."""
        waiting = set(
            Bookmark.objects.filter(exam=exam).values_list("student_id", flat=True)
        )
        waiting.update(
            Attempt.objects.filter(exam=exam).values_list("student_id", flat=True)
        )
        waiting.update(
            Membership.objects.filter(classroom__in=exam.classrooms.all()).values_list(
                "student_id", flat=True
            )
        )
        if not waiting:
            return 0
        students = User.objects.filter(
            pk__in=sorted(waiting)[:PUBLISH_AUDIENCE_LIMIT]
        ).order_by("pk")
        url = exam.get_absolute_url()
        for student in students:
            notify(
                student,
                title=f"آزمون «{exam.title}» منتشر شد",
                body="این آزمون باز شده است و می‌توانی در آن شرکت کنی.",
                kind=Notification.Kind.EXAM,
                url=url,
            )
        return len(students)


class DuplicateExamView(TeacherRequiredMixin, View):
    """Copy an exam into a fresh draft with fully independent questions."""

    def post(self, request, slug):
        source = _owned_exam(request.user, slug)
        with transaction.atomic():
            copy = Exam.objects.create(
                teacher=request.user,
                title=f"{source.title} — کپی",
                slug="",
                description=source.description,
                subject=source.subject,
                level=source.level,
                duration_minutes=source.duration_minutes,
                attempts_allowed=source.attempts_allowed,
                shuffle_questions=source.shuffle_questions,
                shuffle_options=source.shuffle_options,
                show_answers=source.show_answers,
                require_all=source.require_all,
                pass_percent=source.pass_percent,
                wrong_penalty=source.wrong_penalty,
                integrity_monitor=source.integrity_monitor,
                is_private=source.is_private,
                access_code=new_access_code() if source.is_private else "",
                status=Exam.Status.DRAFT,
                revision=0,
                draft_id=uuid.uuid4(),
            )
            copy.classrooms.set(source.classrooms.all())
            Question.objects.bulk_create(
                [
                    Question(
                        exam=copy,
                        client_id=uuid.uuid4().hex,
                        type=question.type,
                        stem=question.stem,
                        topic=question.topic,
                        points=question.points,
                        position=question.position,
                        payload=question.payload,
                        answer_key=question.answer_key,
                        explanation=question.explanation,
                    )
                    for question in source.questions.order_by("position", "id")
                ]
            )
        messages.success(
            request,
            f"نسخه‌ی تازه‌ی «{source.title}» به‌صورت پیش‌نویس ساخته شد؛ "
            "تنظیمات و سؤال‌ها مستقل از آزمون اصلی‌اند.",
        )
        return redirect("exams:builder_edit", slug=copy.slug)


class ArchiveExamView(TeacherRequiredMixin, View):
    """Hide an exam without destroying the report cards built on top of it."""

    def post(self, request, slug):
        exam = _owned_exam(request.user, slug)
        if exam.is_archived:
            messages.error(request, "این آزمون از قبل در بایگانی است.")
            return redirect(f"{reverse('exams:teacher_dashboard')}?view=archived")
        exam.is_archived = True
        exam.archived_at = timezone.now()
        exam.save(update_fields=["is_archived", "archived_at", "updated_at"])
        messages.success(
            request, f"آزمون «{exam.title}» به بایگانی رفت؛ کارنامه‌ها دست‌نخورده می‌مانند."
        )
        return redirect("exams:teacher_dashboard")


class RestoreExamView(TeacherRequiredMixin, View):
    def post(self, request, slug):
        exam = _owned_exam(request.user, slug)
        if not exam.is_archived:
            messages.error(request, "این آزمون در بایگانی نیست.")
            return redirect("exams:teacher_dashboard")
        exam.is_archived = False
        exam.archived_at = None
        exam.save(update_fields=["is_archived", "archived_at", "updated_at"])
        messages.success(request, f"آزمون «{exam.title}» از بایگانی بیرون آمد.")
        return redirect(f"{reverse('exams:teacher_dashboard')}?view=archived")


class DeleteExamView(TeacherRequiredMixin, View):
    """Permanent delete, offered only for exams nobody has taken."""

    def post(self, request, slug):
        exam = _owned_exam(request.user, slug)
        if exam.has_attempts:
            messages.error(
                request,
                "این آزمون کارنامه دارد؛ برای حفظ کارنامه‌ها حذف ممکن نیست. "
                "به‌جای آن آن را بایگانی کن.",
            )
            return redirect("exams:teacher_dashboard")
        title = exam.title
        exam.delete()
        messages.success(request, f"آزمون «{title}» برای همیشه حذف شد.")
        return redirect("exams:teacher_dashboard")
