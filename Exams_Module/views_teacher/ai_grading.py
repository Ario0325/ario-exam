"""AI grading for descriptive answers: endpoint + review rows for the manage page."""

from django.conf import settings
from django.contrib import messages
from django.core.paginator import Paginator
from django.urls import reverse
from django.views import View

from AI_Module import client
from AI_Module.services import ai_grade_pending
from Attempts_Module.models import Answer
from Core_Module.mixins import TeacherRequiredMixin
from Core_Module.templatetags.ario import fa_digits

from .common import REVIEW_PAGE_SIZE, _answer_text, _owned_exam, _redirect_back


def ai_review_context(exam, answers, numbers, request):
    """Rows for the "AI-graded answers" review panel on the manage page.

    ``answers`` only needs the AI-graded rows of the exam; the caller filters
    them in SQL so this never walks every answer of a large exam.
    """
    threshold = int(getattr(settings, "AI_LOW_CONFIDENCE", 60))
    rows = []
    for answer in answers:
        if answer.graded_by != Answer.GradedBy.AI:
            continue
        text = _answer_text(answer)
        rows.append(
            {
                "answer": answer,
                "number": numbers.get(answer.question_id, "—"),
                "text": text,
                "blank": not text,
                "low": answer.ai_confidence is None or answer.ai_confidence < threshold,
            }
        )
    page = Paginator(rows, REVIEW_PAGE_SIZE).get_page(request.GET.get("ap") or 1)
    return {
        "ai_graded_items": page,
        "ai_graded_total": len(rows),
        "ai_configured": client.is_configured(),
        "ai_low_confidence": threshold,
    }


class ExamAIGradeView(TeacherRequiredMixin, View):
    """Grade every pending written answer of one exam with the AI assistant."""

    def post(self, request, slug):
        exam = _owned_exam(request.user, slug)
        outcome = ai_grade_pending(exam, request.user)
        parts = []
        if outcome.total_graded:
            parts.append(f"{fa_digits(outcome.total_graded)} پاسخ با هوش مصنوعی تصحیح شد")
            if outcome.low_confidence:
                parts.append(
                    f"{fa_digits(outcome.low_confidence)} مورد اطمینان کم دارد و بهتر است بازبینی شود"
                )
        if outcome.skipped_files:
            parts.append(
                f"{fa_digits(outcome.skipped_files)} پاسخ فایلی برای بررسی دستی باقی ماند"
            )
        if outcome.error_message:
            if outcome.total_graded:
                messages.warning(
                    request,
                    "؛ ".join(parts) + f"؛ اما برای بقیه: {outcome.error_message}",
                )
            else:
                messages.error(request, outcome.error_message)
        elif outcome.total_graded:
            messages.success(request, "؛ ".join(parts) + ".")
        elif outcome.skipped_files:
            messages.info(request, "؛ ".join(parts) + ".")
        else:
            messages.info(request, "پاسخی در انتظار بررسی وجود ندارد.")
        return _redirect_back(
            request,
            f"{reverse('exams:manage', kwargs={'slug': exam.slug})}#panel-results",
        )
