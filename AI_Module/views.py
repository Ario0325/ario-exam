"""Teacher-facing AI studio: describe an exam, preview it, and turn it into a draft."""

import uuid
from datetime import datetime, timedelta

from django.conf import settings
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Count, Max, Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views import View
from django.views.generic import TemplateView

from Core_Module.mixins import TeacherRequiredMixin
from Core_Module.templatetags.ario import fa_digits
from Exams_Module.models import Exam
from Questions_Module.models import Question
from Questions_Module.payloads import build_payload

from . import client
from .exceptions import AIError
from .models import AIUsageLog
from .normalize import answer_summary, type_label
from .prompts import GENERATION_TYPES, TYPE_LABELS
from .services import generate_exam

MIN_PROMPT_CHARS = 5
MAX_PROMPT_CHARS = 1500
MAX_QUESTIONS = 15
DEFAULT_TYPES = ("single", "truefalse", "short", "essay")
PREVIEW_SESSION_KEY = "ai_generation_preview"
PREVIEW_TTL_MINUTES = 30
FALLBACK_TITLE = "آزمون طراحی‌شده با هوش مصنوعی"


def _default_form():
    return {
        "prompt": "",
        "count": 5,
        "types": list(DEFAULT_TYPES),
        "subject": Exam.Subject.MATH,
        "level": Exam.Level.INTERMEDIATE,
        "duration": 45,
    }


def _as_int(value, default):
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return default


def _clean_form(post):
    """Validate the studio form; return ``(form, errors)`` with Persian messages."""
    errors = {}
    raw_prompt = str(post.get("prompt") or "").strip()
    prompt = raw_prompt[:MAX_PROMPT_CHARS]
    if len(raw_prompt) < MIN_PROMPT_CHARS:
        errors["prompt"] = "درخواستت را کمی کامل‌تر بنویس (حداقل ۵ نویسه)."
    elif len(raw_prompt) > MAX_PROMPT_CHARS:
        errors["prompt"] = f"درخواست طولانی است؛ حداکثر {fa_digits(MAX_PROMPT_CHARS)} نویسه مجاز است."

    count = _as_int(post.get("count"), 5)
    if count < 1 or count > MAX_QUESTIONS:
        errors["count"] = f"تعداد سؤال باید بین ۱ تا {fa_digits(MAX_QUESTIONS)} باشد."
        count = max(1, min(MAX_QUESTIONS, count))

    requested_types = [
        value for value in post.getlist("types") if value in GENERATION_TYPES
    ]
    types = [value for value in GENERATION_TYPES if value in set(requested_types)]
    if not types:
        errors["types"] = "حداقل یک نوع سؤال انتخاب کن."

    subject = post.get("subject")
    if subject not in Exam.Subject.values:
        subject = Exam.Subject.MATH
    level = post.get("level")
    if level not in Exam.Level.values:
        level = Exam.Level.INTERMEDIATE
    duration = _as_int(post.get("duration"), 45)
    duration = max(5, min(300, duration))

    form = {
        "prompt": prompt,
        "count": count,
        "types": types,
        "subject": subject,
        "level": level,
        "duration": duration,
    }
    return form, errors


def _owned_target(request, slug):
    """Resolve a ``?exam=slug`` target that the teacher may still edit."""
    slug = (slug or "").strip()
    if not slug:
        return None, ""
    exam = Exam.objects.filter(slug=slug, teacher=request.user).first()
    if exam is None:
        return None, ""
    if exam.is_archived:
        return None, "این آزمون در بایگانی است؛ سؤال‌های تازه در یک آزمون جدید ساخته می‌شوند."
    if exam.has_attempts:
        return None, (
            "این آزمون تلاش ثبت‌شده دارد و ساختار سؤال‌هایش قفل است؛ "
            "سؤال‌های تازه در یک آزمون جدید ساخته می‌شوند."
        )
    return exam, ""


def _usage_context(user):
    now = timezone.now()
    day_start = timezone.localtime(now).replace(hour=0, minute=0, second=0, microsecond=0)
    totals = AIUsageLog.objects.filter(
        teacher=user, created_at__gte=day_start
    ).aggregate(tokens=Sum("total_tokens"), calls=Count("id"))
    return {
        "today_tokens": totals["tokens"] or 0,
        "today_calls": totals["calls"] or 0,
        "daily_limit": int(getattr(settings, "AI_DAILY_TOKEN_LIMIT", 300_000)),
        "recent_logs": list(AIUsageLog.objects.filter(teacher=user)[:5]),
    }


def _preview_items(preview):
    items = []
    for index, question in enumerate(preview.get("questions") or [], start=1):
        items.append(
            {
                "index": index,
                "q": question,
                "type_label": type_label(question.get("type")),
                "answer": (preview.get("answers") or [""] * index)[index - 1],
            }
        )
    return items


def _preview_summary(preview, items):
    """Compact header facts for the preview panel (subject, level, duration, points)."""
    settings_snapshot = preview.get("settings") or {}
    points = 0
    for question in preview.get("questions") or []:
        try:
            points += max(0, int(question.get("points") or 0))
        except (TypeError, ValueError):
            continue
    return {
        "count": len(items),
        "points": points,
        "duration": settings_snapshot.get("duration"),
        "subject": dict(Exam.Subject.choices).get(settings_snapshot.get("subject"), ""),
        "level": dict(Exam.Level.choices).get(settings_snapshot.get("level"), ""),
    }


def _studio_context(
    request,
    *,
    form=None,
    errors=None,
    error_message="",
    preview=None,
    preview_error="",
    target_slug=None,
):
    form = form or _default_form()
    if preview is not None and target_slug is None:
        target_slug = preview.get("target_exam") or ""
    target_exam, target_notice = _owned_target(request, target_slug)
    checked = set(form.get("types") or [])
    preview_items = _preview_items(preview) if preview else []
    context = {
        "form": form,
        "errors": errors or {},
        "error_message": error_message,
        "preview": preview,
        "preview_items": preview_items,
        "preview_summary": _preview_summary(preview, preview_items) if preview else None,
        "preview_error": preview_error,
        "ai_ready": client.is_configured(),
        "target_exam": target_exam,
        "target_notice": target_notice,
        "type_choices": [
            {"value": value, "label": TYPE_LABELS[value], "checked": value in checked}
            for value in GENERATION_TYPES
        ],
        "subjects": Exam.Subject.choices,
        "levels": Exam.Level.choices,
        "count_options": list(range(1, MAX_QUESTIONS + 1)),
        "max_prompt_chars": MAX_PROMPT_CHARS,
        "usage": _usage_context(request.user),
        "meta": {
            "title": "دستیار هوش مصنوعی | آریو",
            "description": "طراحی آزمون با هوش مصنوعی و تصحیح خودکار پاسخ‌های تشریحی.",
            "robots": "noindex, nofollow",
        },
    }
    return context


class AIStudioView(TeacherRequiredMixin, TemplateView):
    template_name = "ai/studio.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(_studio_context(self.request, target_slug=self.request.GET.get("exam")))
        return context


class AIGenerateView(TeacherRequiredMixin, View):
    """POST: ask the model for an exam and render a reviewable preview."""

    def post(self, request):
        form, errors = _clean_form(request.POST)
        target_exam, _ = _owned_target(request, request.POST.get("target_exam"))
        if errors:
            context = _studio_context(
                request,
                form=form,
                errors=errors,
                target_slug=target_exam.slug if target_exam else "",
            )
            return self._render(request, context)
        try:
            generated = generate_exam(
                request.user,
                prompt=form["prompt"],
                count=form["count"],
                types=form["types"],
                subject=form["subject"],
                level=form["level"],
                exam=target_exam,
            )
        except AIError as error:
            context = _studio_context(
                request,
                form=form,
                error_message=error.user_message,
                target_slug=target_exam.slug if target_exam else "",
            )
            return self._render(request, context)

        preview = {
            "token": uuid.uuid4().hex,
            "created_at": timezone.now().isoformat(),
            "title": generated["title"] or FALLBACK_TITLE,
            "description": generated["description"],
            "questions": generated["questions"],
            "answers": [answer_summary(item) for item in generated["questions"]],
            "settings": {
                "subject": form["subject"],
                "level": form["level"],
                "duration": form["duration"],
            },
            "target_exam": target_exam.slug if target_exam else "",
            "requested": generated["requested"],
            "skipped": generated["skipped"],
            "prompt": form["prompt"],
            "count": form["count"],
            "types": form["types"],
        }
        request.session[PREVIEW_SESSION_KEY] = preview
        context = _studio_context(
            request,
            form=form,
            preview=preview,
            target_slug=preview["target_exam"],
        )
        return self._render(request, context)

    @staticmethod
    def _render(request, context):
        return render(request, "ai/studio.html", context)


def _load_preview(request, token):
    preview = request.session.get(PREVIEW_SESSION_KEY)
    if not isinstance(preview, dict) or not token or preview.get("token") != token:
        return None
    try:
        created = datetime.fromisoformat(str(preview.get("created_at") or ""))
    except (TypeError, ValueError):
        return None
    if timezone.is_naive(created):
        created = timezone.make_aware(created)
    if timezone.now() - created > timedelta(minutes=PREVIEW_TTL_MINUTES):
        return None
    return preview


def _form_from_preview(preview):
    settings_snapshot = preview.get("settings") or {}
    return {
        "prompt": preview.get("prompt") or "",
        "count": preview.get("count") or 5,
        "types": preview.get("types") or list(DEFAULT_TYPES),
        "subject": settings_snapshot.get("subject", Exam.Subject.MATH),
        "level": settings_snapshot.get("level", Exam.Level.INTERMEDIATE),
        "duration": settings_snapshot.get("duration", 45),
    }


def _question_rows(questions):
    rows = []
    for question in questions:
        payload, answer_key = build_payload(question)
        rows.append((question, payload, answer_key))
    return rows


class AICreateExamView(TeacherRequiredMixin, View):
    """POST: turn the selected preview questions into a real draft exam."""

    def post(self, request):
        token = str(request.POST.get("token") or "").strip()
        preview = _load_preview(request, token)
        if preview is None:
            messages.error(
                request, "پیش‌نمایش منقضی یا نامعتبر شده است؛ دوباره از هوش مصنوعی بخواه آزمون را طراحی کند."
            )
            return redirect("ai:studio")

        questions = preview.get("questions") or []
        selected = []
        for raw in request.POST.getlist("selected"):
            index = _as_int(raw, 0)
            if 1 <= index <= len(questions) and index not in selected:
                selected.append(index)
        selected.sort()

        def rerender(preview_error, title_value=None, description_value=None):
            form = _form_from_preview(preview)
            updated_preview = preview
            if title_value is not None:
                updated_preview = {**updated_preview, "title": title_value}
            if description_value is not None:
                updated_preview = {**updated_preview, "description": description_value}
            context = _studio_context(
                request,
                form=form,
                preview=updated_preview,
                preview_error=preview_error,
                target_slug=updated_preview.get("target_exam") or "",
            )
            return AIGenerateView._render(request, context)

        if not selected:
            return rerender("حداقل یک سؤال را برای ساخت آزمون انتخاب کن.")

        title = str(request.POST.get("title") or preview.get("title") or "").strip()[:180]
        title = title or FALLBACK_TITLE
        if "description" in request.POST:
            description = str(request.POST.get("description") or "").strip()[:2000]
        else:
            description = str(preview.get("description") or "").strip()[:2000]

        try:
            rows = _question_rows([questions[index - 1] for index in selected])
        except ValidationError as error:
            message = error.messages[0] if error.messages else str(error)
            return rerender(f"سؤال‌های انتخابی معتبر نیستند: {message}")

        target_slug = preview.get("target_exam") or ""
        with transaction.atomic():
            if target_slug:
                exam = get_object_or_404(
                    Exam, slug=target_slug, teacher=request.user
                )
                if exam.is_archived or exam.has_attempts:
                    messages.error(
                        request,
                        "ساختار این آزمون دیگر قابل تغییر نیست؛ دوباره درخواست بده تا آزمون جدیدی ساخته شود.",
                    )
                    return redirect("ai:studio")
                start = (
                    exam.questions.aggregate(highest=Max("position"))["highest"] or 0
                )
                Question.objects.bulk_create(
                    [
                        Question(
                            exam=exam,
                            client_id=uuid.uuid4().hex,
                            type=question["type"],
                            stem=question["stem"],
                            topic=question.get("topic", ""),
                            points=question["points"],
                            position=start + offset,
                            payload=payload,
                            answer_key=answer_key,
                            explanation=question.get("explanation", ""),
                        )
                        for offset, (question, payload, answer_key) in enumerate(
                            rows, start=1
                        )
                    ]
                )
                action_url = reverse("exams:builder_edit", kwargs={"slug": exam.slug})
                success_text = (
                    f"{fa_digits(len(rows))} سؤال تازه با هوش مصنوعی به آزمون «{exam.title}» افزوده شد."
                )
            else:
                settings_snapshot = preview.get("settings") or {}
                subject = settings_snapshot.get("subject")
                if subject not in Exam.Subject.values:
                    subject = Exam.Subject.OTHER
                level = settings_snapshot.get("level")
                if level not in Exam.Level.values:
                    level = Exam.Level.INTERMEDIATE
                duration = max(
                    5, min(300, _as_int(settings_snapshot.get("duration"), 45))
                )
                exam = Exam.objects.create(
                    teacher=request.user,
                    title=title,
                    slug="",
                    description=description,
                    subject=subject,
                    level=level,
                    duration_minutes=duration,
                    status=Exam.Status.DRAFT,
                    revision=0,
                    draft_id=uuid.uuid4(),
                )
                Question.objects.bulk_create(
                    [
                        Question(
                            exam=exam,
                            client_id=uuid.uuid4().hex,
                            type=question["type"],
                            stem=question["stem"],
                            topic=question.get("topic", ""),
                            points=question["points"],
                            position=position,
                            payload=payload,
                            answer_key=answer_key,
                            explanation=question.get("explanation", ""),
                        )
                        for position, (question, payload, answer_key) in enumerate(
                            rows, start=1
                        )
                    ]
                )
                action_url = reverse("exams:builder_edit", kwargs={"slug": exam.slug})
                success_text = (
                    f"آزمون «{exam.title}» با {fa_digits(len(rows))} سؤال طراحی شد؛ "
                    "پیش‌نویس آماده‌ی ویرایش و انتشار است."
                )
        request.session.pop(PREVIEW_SESSION_KEY, None)
        messages.success(request, success_text)
        return redirect(action_url)
