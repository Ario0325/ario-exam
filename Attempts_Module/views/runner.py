"""Exam runner: taking an exam, autosave, uploads, submit and integrity events."""

import json
import os
from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import FileResponse, Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.utils import timezone
from django.views import View
from django.views.generic import TemplateView
from PIL import Image, UnidentifiedImageError

from Attempts_Module.models import Answer, Attempt, IntegrityEvent
from Attempts_Module.services import (
    attempt_transaction,
    ordered_questions,
    save_answers,
    start_attempt,
    submit_attempt,
)
from Core_Module.mixins import StudentRequiredMixin
from Core_Module.templatetags.ario import fa_digits
from Exams_Module.access import exam_access
from Exams_Module.models import Exam
from Questions_Module.models import Question
from Questions_Module.payloads import UPLOAD_EXT_WHITELIST

from .common import _question_view

MAX_UPLOAD_MB = 20


IMAGE_EXTS = {"png", "jpg", "jpeg", "webp", "gif"}


def _safe_name(name):
    """Keep the display name printable and path-free; it is only ever shown back."""
    cleaned = os.path.basename(str(name)).replace("\x00", "")
    cleaned = "".join(ch for ch in cleaned if ch.isprintable()).strip()
    return cleaned[:255] or "پاسخ"


def _is_valid_image(upload):
    upload.seek(0)
    try:
        with Image.open(upload) as image:
            image.verify()
        return True
    except (UnidentifiedImageError, OSError, ValueError):
        return False
    finally:
        upload.seek(0)


def _upload_limit(question):
    """Bytes a student may upload for this question.

    The payload is student-visible JSON, so the teacher's setting is only a
    request: the server always keeps the final say on size.
    """
    try:
        asked_mb = int(question.payload.get("max_size_mb", MAX_UPLOAD_MB))
    except (TypeError, ValueError):
        asked_mb = MAX_UPLOAD_MB
    return min(max(asked_mb, 1), MAX_UPLOAD_MB) * 1024 * 1024


INTEGRITY_MAX_EVENTS = 500


INTEGRITY_DEBOUNCE_SECONDS = 2


class TakeExamView(StudentRequiredMixin, TemplateView):
    template_name = "attempts/take_exam.html"

    def dispatch(self, request, *args, **kwargs):
        self.exam = get_object_or_404(
            Exam.objects.select_related("teacher"), slug=kwargs["slug"]
        )
        return super().dispatch(request, *args, **kwargs)

    def get(self, request, *args, **kwargs):
        allowed, reason = exam_access(request, self.exam)
        if not allowed:
            messages.error(
                request,
                "برای شرکت در این آزمون ابتدا کد ورود را وارد کن."
                if reason == "code"
                else "این آزمون مخصوص اعضای کلاس است؛ ابتدا با کد عضویت کلاس وارد شو.",
            )
            return redirect("exams:detail", slug=self.exam.slug)
        try:
            self.attempt = start_attempt(request.user, self.exam)
        except ValidationError as error:
            messages.error(request, error.message)
            return redirect("exams:detail", slug=self.exam.slug)

        if not self.attempt.is_in_progress:
            return redirect("attempts:result", pk=self.attempt.pk)
        if timezone.now() > self.attempt.deadline_at:
            self.attempt.status = Attempt.Status.EXPIRED
            self.attempt.save(update_fields=["status", "updated_at"])
            messages.error(request, "زمان این آزمون به پایان رسیده است.")
            return redirect("exams:detail", slug=self.exam.slug)
        return super().get(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        answer_rows = list(self.attempt.answers.all())
        answers = {answer.question_id: answer for answer in answer_rows}
        answered = [
            answer
            for answer in answers.values()
            if answer.response not in (None, {}, []) or answer.file
        ]
        questions = [
            _question_view(question, self.attempt, answers.get(question.id), index + 1)
            for index, question in enumerate(ordered_questions(self.attempt))
        ]
        context.update(
            {
                "exam": self.exam,
                "attempt": self.attempt,
                "questions": questions,
                "answered_count": len(answered),
                "autosave_url": reverse("attempts:autosave", args=[self.attempt.pk]),
                "submit_url": reverse("attempts:submit", args=[self.attempt.pk]),
                "result_url": reverse("attempts:result", args=[self.attempt.pk]),
                "integrity_url": (
                    reverse("attempts:integrity", args=[self.attempt.pk])
                    if self.exam.integrity_monitor
                    else ""
                ),
                "deadline_iso": self.attempt.deadline_at.isoformat(),
                "initial_state": {
                    "answers": {
                        str(answer.question_id): answer.response
                        for answer in answer_rows
                        if answer.response not in (None, {}, [])
                    },
                    "flags": {
                        str(answer.question_id): True
                        for answer in answer_rows
                        if answer.flagged
                    },
                },
                "meta": {
                    "title": f"{self.exam.title} | آریو",
                    "description": "صفحه‌ی شرکت در آزمون؛ پاسخ‌ها به‌صورت خودکار ذخیره می‌شوند.",
                    "robots": "noindex, nofollow",
                },
            }
        )
        return context


class AutosaveView(StudentRequiredMixin, View):
    def post(self, request, pk):
        attempt = get_object_or_404(Attempt, pk=pk, student=request.user)
        if request.content_type and request.content_type.startswith("multipart/"):
            return self._upload(request, attempt)
        try:
            payload = json.loads(request.body or "{}")
        except json.JSONDecodeError:
            return JsonResponse({"ok": False, "error": "داده‌ی نامعتبر."}, status=400)
        if not isinstance(payload, dict):
            return JsonResponse({"ok": False, "error": "داده‌ی نامعتبر."}, status=400)
        raw_seq = payload.get("client_seq")
        client_seq = None
        if raw_seq is not None:
            if isinstance(raw_seq, bool) or not isinstance(raw_seq, (int, float)):
                return JsonResponse(
                    {"ok": False, "error": "داده‌ی نامعتبر."}, status=400
                )
            client_seq = int(raw_seq)
        try:
            result = save_answers(
                attempt,
                payload.get("answers", {}),
                payload.get("flags", {}),
                client_seq=client_seq,
            )
        except ValidationError as error:
            return JsonResponse({"ok": False, "error": error.message}, status=400)
        return JsonResponse(
            {
                "ok": True,
                "saved": result.saved,
                "revision": result.revision,
                "stale": result.stale,
                "saved_at": timezone.now().isoformat(),
            }
        )

    def _upload(self, request, attempt):
        try:
            question_id = int(request.POST.get("question_id"))
        except (TypeError, ValueError):
            return JsonResponse({"ok": False, "error": "سؤال نامعتبر است."}, status=400)
        question = get_object_or_404(
            Question, pk=question_id, exam=attempt.exam, type="upload"
        )
        upload = request.FILES.get("file")
        if not upload:
            return JsonResponse({"ok": False, "error": "فایلی انتخاب نشده است."}, status=400)
        max_size = _upload_limit(question)
        ext = os.path.splitext(upload.name)[1].lower().lstrip(".")
        allowed = {
            str(item).lower().lstrip(".")
            for item in question.payload.get("exts", [])
        } & UPLOAD_EXT_WHITELIST
        if ext not in allowed:
            return JsonResponse({"ok": False, "error": "پسوند فایل مجاز نیست."}, status=400)
        if upload.size > max_size:
            return JsonResponse(
                {
                    "ok": False,
                    "error": f"حجم فایل بیش از حد مجاز است ({fa_digits(max_size // (1024 * 1024))} مگابایت).",
                },
                status=400,
            )
        if ext in IMAGE_EXTS and not _is_valid_image(upload):
            return JsonResponse({"ok": False, "error": "محتوای فایل تصویر معتبر نیست."}, status=400)
        try:
            with attempt_transaction(attempt):
                answer, _ = Answer.objects.update_or_create(
                    attempt=attempt,
                    question=question,
                    defaults={
                        "file": upload,
                        "file_name": _safe_name(upload.name),
                        "file_size": upload.size,
                        "response": {"name": _safe_name(upload.name)},
                    },
                )
        except ValidationError as error:
            return JsonResponse({"ok": False, "error": error.message}, status=400)
        return JsonResponse({"ok": True, "name": answer.file_name})


class AnswerFileView(LoginRequiredMixin, View):
    """Serves an uploaded answer to its owner and to the exam's teacher only.

    ``/media/`` has no ownership notion, so every link must go through here and
    the download is forced (never inline) to stop an uploaded file executing.
    """

    def get(self, request, attempt, answer_id):
        answer = get_object_or_404(Answer.objects.select_related("attempt__exam"), pk=answer_id, attempt_id=attempt)
        if not answer.file:
            raise Http404
        user = request.user
        is_owner = user.is_authenticated and answer.attempt.student_id == user.pk
        is_teacher = user.is_authenticated and answer.attempt.exam.teacher_id == user.pk
        if not (is_owner or is_teacher or user.is_superuser):
            raise PermissionDenied
        return FileResponse(
            answer.file,
            as_attachment=True,
            filename=_safe_name(answer.file_name or os.path.basename(answer.file.name)),
        )


class SubmitAttemptView(StudentRequiredMixin, View):
    def post(self, request, pk):
        attempt = get_object_or_404(Attempt, pk=pk, student=request.user)
        try:
            attempt = submit_attempt(attempt)
        except ValidationError as error:
            return JsonResponse({"ok": False, "error": error.message}, status=400)
        return JsonResponse(
            {
                "ok": True,
                "result_url": reverse("attempts:result", args=[attempt.pk]),
            }
        )


class IntegrityEventView(StudentRequiredMixin, View):
    """Record a light-weight integrity signal (tab hidden / copy / paste)."""

    def post(self, request, pk):
        attempt = get_object_or_404(
            Attempt.objects.select_related("exam"), pk=pk, student=request.user
        )
        if not attempt.exam.integrity_monitor or not attempt.is_in_progress:
            return JsonResponse({"ok": False}, status=400)
        try:
            payload = json.loads(request.body or "{}")
        except json.JSONDecodeError:
            return JsonResponse({"ok": False, "error": "داده‌ی نامعتبر."}, status=400)
        if not isinstance(payload, dict):
            return JsonResponse({"ok": False, "error": "داده‌ی نامعتبر."}, status=400)
        kind = payload.get("kind")
        if kind not in IntegrityEvent.Kind.values:
            return JsonResponse({"ok": False, "error": "نوع رویداد نامعتبر."}, status=400)
        now = timezone.now()
        total = attempt.integrity_events.count()
        duplicate = attempt.integrity_events.filter(
            kind=kind,
            created_at__gte=now - timedelta(seconds=INTEGRITY_DEBOUNCE_SECONDS),
        ).exists()
        if not duplicate and total < INTEGRITY_MAX_EVENTS:
            IntegrityEvent.objects.create(attempt=attempt, kind=kind)
            total += 1
        return JsonResponse({"ok": True, "total": total})
