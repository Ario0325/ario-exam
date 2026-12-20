"""Mistake-practice sessions with instant feedback (never affects scores)."""

import json
import random
from types import SimpleNamespace

from django.contrib import messages
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.utils import timezone
from django.views import View
from django.views.generic import TemplateView

from Attempts_Module.models import Attempt, PracticeSession
from Attempts_Module.services import ordered_questions
from Core_Module.mixins import StudentRequiredMixin
from Questions_Module.grading import grade_question
from Questions_Module.models import Question

from .common import _correct_text, _question_view

PRACTICE_TYPES = {
    "single",
    "multi",
    "truefalse",
    "fill",
    "numeric",
    "short",
    "matching",
    "ordering",
}


def _practicable(question):
    """Whether a question can be rehearsed with instant automatic feedback."""
    if question.type not in PRACTICE_TYPES:
        return False
    if question.type == "short" and not (question.answer_key or {}).get("accepts"):
        return False
    return True


def _practice_orders(session, questions):
    """Deterministic shuffled option order per practice session.

    Seeded by the session id so a reload keeps the same layout, while the
    answer never sits in its original (often correct-first) position.
    """
    orders = {}
    for question in questions:
        rng = random.Random(f"{session.pk}:{question.pk}")
        payload = question.payload or {}
        qid = str(question.pk)
        if question.type in {"single", "multi"}:
            ids = [option["id"] for option in payload.get("options", [])]
            rng.shuffle(ids)
            orders[qid] = ids
        elif question.type == "matching":
            ids = [option["id"] for option in payload.get("right", [])]
            rng.shuffle(ids)
            orders[f"m{qid}"] = ids
        elif question.type == "ordering":
            ids = [option["id"] for option in payload.get("items", [])]
            rng.shuffle(ids)
            orders[f"i{qid}"] = ids
    return orders


class PracticeStartView(StudentRequiredMixin, View):
    """Create a low-stakes practice session from the questions missed."""

    def post(self, request, pk):
        attempt = get_object_or_404(
            Attempt.objects.select_related("exam"), pk=pk, student=request.user
        )
        exam = attempt.exam
        if attempt.is_in_progress:
            messages.info(request, "این آزمون هنوز تمام نشده است؛ اول آزمون را کامل کن.")
            return redirect("attempts:take", slug=exam.slug)
        if not exam.show_answers:
            messages.error(
                request,
                "معلم نمایش پاسخ‌ها را برای این آزمون بسته است؛ تمرین اشتباهات در دسترس نیست.",
            )
            return redirect("attempts:result", pk=attempt.pk)
        answers = {answer.question_id: answer for answer in attempt.answers.all()}
        missed = []
        for question in ordered_questions(attempt):
            if not _practicable(question):
                continue
            answer = answers.get(question.id)
            if answer is not None and answer.is_correct:
                continue
            missed.append(question.id)
        if not missed:
            messages.info(
                request, "در این آزمون پاسخ نادرستی نداری؛ چیزی برای تمرین نمانده است!"
            )
            return redirect("attempts:result", pk=attempt.pk)
        session = PracticeSession.objects.create(
            student=request.user,
            exam=exam,
            source_attempt=attempt,
            question_ids=missed,
        )
        return redirect("attempts:practice", pk=session.pk)


class PracticeView(StudentRequiredMixin, TemplateView):
    template_name = "attempts/practice.html"

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return super().dispatch(request, *args, **kwargs)
        self.session = get_object_or_404(
            PracticeSession.objects.select_related("exam", "source_attempt"),
            pk=kwargs["pk"],
            student=request.user,
        )
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        session = self.session
        by_id = {
            question.pk: question
            for question in Question.objects.filter(pk__in=session.question_ids or [])
        }
        ordered = [
            by_id[question_id]
            for question_id in (session.question_ids or [])
            if question_id in by_id
        ]
        shim = SimpleNamespace(option_orders=_practice_orders(session, ordered))
        results = session.results or {}
        rows = []
        for index, question in enumerate(ordered, start=1):
            saved = results.get(str(question.pk)) or {}
            fake_answer = (
                SimpleNamespace(response=saved.get("response"), flagged=False)
                if saved
                else None
            )
            view = _question_view(question, shim, fake_answer, index)
            view["checked"] = bool(saved)
            view["correct"] = bool(saved.get("correct"))
            view["correct_text"] = _correct_text(question)
            view["explanation"] = question.explanation or ""
            rows.append(view)
        source = session.source_attempt
        context.update(
            {
                "session": session,
                "exam": session.exam,
                "source_attempt": source,
                "rows": rows,
                "total": len(rows),
                "answered_count": session.answered_count,
                "correct_count": session.correct_count,
                "is_complete": session.is_complete,
                "check_url": reverse("attempts:practice_check", args=[session.pk]),
                "restart_url": (
                    reverse("attempts:practice_start", args=[source.pk])
                    if source
                    else ""
                ),
                "back_url": (
                    reverse("attempts:result", args=[source.pk])
                    if source
                    else reverse("attempts:my_results")
                ),
                "meta": {
                    "title": "تمرین اشتباهات | آریو",
                    "description": "پاسخ‌های نادرست را با بازخورد فوری تمرین کن؛ این تمرین روی نمره و تعداد تلاش‌ها اثری ندارد.",
                    "robots": "noindex, nofollow",
                },
            }
        )
        return context


class PracticeCheckView(StudentRequiredMixin, View):
    """Grade one rehearsal answer on the spot; never touches Attempt rows."""

    def post(self, request, pk):
        session = get_object_or_404(
            PracticeSession.objects.select_related("exam"),
            pk=pk,
            student=request.user,
        )
        try:
            payload = json.loads(request.body or "{}")
        except json.JSONDecodeError:
            return JsonResponse({"ok": False, "error": "داده‌ی نامعتبر."}, status=400)
        if not isinstance(payload, dict):
            return JsonResponse({"ok": False, "error": "داده‌ی نامعتبر."}, status=400)
        try:
            question_id = int(payload.get("question_id"))
        except (TypeError, ValueError):
            return JsonResponse({"ok": False, "error": "سؤال نامعتبر."}, status=400)
        if question_id not in (session.question_ids or []):
            return JsonResponse(
                {"ok": False, "error": "این سؤال در این تمرین نیست."}, status=400
            )
        question = get_object_or_404(Question, pk=question_id)
        if not _practicable(question):
            return JsonResponse(
                {"ok": False, "error": "این نوع سؤال در تمرین خودکار بررسی نمی‌شود."},
                status=400,
            )
        results = dict(session.results or {})
        key = str(question_id)
        if key not in results:
            response = payload.get("response")
            is_correct, earned = grade_question(question, response)
            results[key] = {
                "correct": bool(is_correct),
                "response": response,
                "points": float(earned or 0),
                "at": timezone.now().isoformat(),
            }
            responses = dict(session.responses or {})
            responses[key] = response
            session.results = results
            session.responses = responses
            if session.total and len(results) >= session.total and not session.completed_at:
                session.completed_at = timezone.now()
            session.save(update_fields=["results", "responses", "completed_at"])
        row = results[key]
        return JsonResponse(
            {
                "ok": True,
                "correct": bool(row.get("correct")),
                "correct_text": _correct_text(question),
                "explanation": question.explanation or "",
                "answered_count": session.answered_count,
                "correct_count": session.correct_count,
                "total": session.total,
                "complete": session.is_complete,
            }
        )
