"""High-level AI workflows: exam generation and descriptive-answer grading.

Token discipline lives here:

* generation is exactly one call per teacher request;
* grading groups pending answers by attempt and sends at most
  ``AI_GRADE_BATCH_SIZE`` answers per call, skipping blank answers and
  file uploads (which need a human);
* every prompt is bounded (stems, rubrics and answers are truncated) and every
  call is logged in ``AIUsageLog`` so the rate limit and daily budget can be
  enforced before spending more tokens.
"""

import time
from collections import defaultdict
from dataclasses import dataclass
from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db.models import Sum
from django.utils import timezone

from Attempts_Module.models import Answer, Attempt
from Attempts_Module.services import apply_ai_grades
from Exams_Module.models import Exam

from . import client
from .exceptions import AIError
from .models import AIUsageLog
from .normalize import extract_generated
from .prompts import (
    GRADING_SYSTEM,
    build_generation_system,
    build_generation_user,
    build_grading_user,
    generation_max_tokens,
    grading_max_tokens,
)

GRADE_STEP = Decimal("0.25")
PERSIAN_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")


@dataclass
class GradeOutcome:
    """Result of one AI grading run, including partial success information."""

    ai_graded: int = 0
    blank_graded: int = 0
    skipped_files: int = 0
    low_confidence: int = 0
    attempts_touched: int = 0
    remaining_pending: int = 0
    error_code: str = ""
    error_message: str = ""

    @property
    def total_graded(self):
        return self.ai_graded + self.blank_graded


def _ensure_ready():
    if not getattr(settings, "AI_ENABLED", True):
        raise AIError("disabled", client.error_message("disabled"))
    if not client.is_configured():
        raise AIError("not_configured", client.error_message("not_configured"))


def _quota_check(teacher):
    """Stop runaway spending: a sliding call window plus a daily token budget."""
    now = timezone.now()
    window_minutes = max(1, int(getattr(settings, "AI_RATE_LIMIT_WINDOW_MINUTES", 10)))
    max_calls = max(1, int(getattr(settings, "AI_RATE_LIMIT_CALLS", 30)))
    recent_calls = AIUsageLog.objects.filter(
        teacher=teacher, created_at__gte=now - timedelta(minutes=window_minutes)
    ).count()
    if recent_calls >= max_calls:
        raise AIError(
            "quota",
            "تعداد درخواست‌های هوش مصنوعی در بازه‌ی کوتاه زیاد شده است؛ چند دقیقه‌ی دیگر دوباره تلاش کن.",
        )
    daily_limit = int(getattr(settings, "AI_DAILY_TOKEN_LIMIT", 300_000))
    if daily_limit > 0:
        local_now = timezone.localtime(now)
        day_start = local_now.replace(hour=0, minute=0, second=0, microsecond=0)
        used = (
            AIUsageLog.objects.filter(teacher=teacher, created_at__gte=day_start).aggregate(
                total=Sum("total_tokens")
            )["total"]
            or 0
        )
        if used >= daily_limit:
            raise AIError(
                "quota",
                "سقف مصرف روزانه‌ی هوش مصنوعی برای تو پر شده است؛ فردا دوباره امتحان کن.",
            )


def _call(teacher, kind, exam, system, user, *, max_tokens, temperature):
    """Run one logged, quota-checked provider call and return its JSON object."""
    _ensure_ready()
    _quota_check(teacher)
    model = str(getattr(settings, "AI_MODEL", "") or "")
    started = time.monotonic()
    try:
        result = client.chat_json(
            system, user, max_tokens=max_tokens, temperature=temperature
        )
    except AIError as error:
        AIUsageLog.objects.create(
            teacher=teacher,
            exam=exam,
            kind=kind,
            model=model[:80],
            success=False,
            error_code=error.code[:40],
            latency_ms=int((time.monotonic() - started) * 1000),
        )
        raise
    AIUsageLog.objects.create(
        teacher=teacher,
        exam=exam,
        kind=kind,
        model=(result.model or model)[:80],
        prompt_tokens=result.prompt_tokens,
        completion_tokens=result.completion_tokens,
        total_tokens=result.total_tokens,
        cached_tokens=result.cached_tokens,
        latency_ms=result.latency_ms,
        success=True,
    )
    return result.data


def generate_exam(teacher, *, prompt, count, types, subject, level, exam=None):
    """Design an exam from a teacher's request in a single API call."""
    subject_label = dict(Exam.Subject.choices).get(subject, subject)
    level_label = dict(Exam.Level.choices).get(level, level)
    system = build_generation_system(types)
    user = build_generation_user(
        prompt=prompt,
        count=count,
        types=types,
        subject_label=subject_label,
        level_label=level_label,
    )
    data = _call(
        teacher,
        AIUsageLog.Kind.GENERATE,
        exam,
        system,
        user,
        max_tokens=generation_max_tokens(count),
        temperature=0.4,
    )
    generated = extract_generated(data, count=count)
    generated["requested"] = count
    return generated


def _student_text(answer):
    """Readable text of a pending answer; uploads return an empty string."""
    if answer.file:
        return ""
    response = answer.response
    if isinstance(response, str):
        return response.strip()
    if isinstance(response, dict):
        for value in response.values():
            if isinstance(value, str) and value.strip():
                return value.strip()
    if isinstance(response, list):
        return " ".join(
            str(item).strip()
            for item in response
            if isinstance(item, (str, int, float)) and str(item).strip()
        ).strip()
    return ""


def _rubric(question):
    payload = question.payload or {}
    key = question.answer_key or {}
    parts = []
    if question.type == "essay":
        guide = str(payload.get("guide") or "").strip()
        if guide:
            parts.append(f"راهنمای تصحیح: {guide}")
    elif question.type == "short":
        accepts = [str(item) for item in (key.get("accepts") or []) if str(item).strip()]
        if accepts:
            parts.append("پاسخ‌های قابل‌قبول: " + "، ".join(accepts))
    if question.explanation:
        parts.append(f"پاسخ درست: {question.explanation}")
    if not parts:
        parts.append("پاسخ را از نظر درستی علمی، کامل بودن و ارتباط با صورت سؤال ارزیابی کن.")
    return " ".join(parts)


def _as_decimal(value):
    if value is None or isinstance(value, bool):
        return None
    text = (
        str(value)
        .translate(PERSIAN_DIGITS)
        .replace("٫", ".")
        .replace(",", "")
        .strip()
    )
    try:
        number = Decimal(text)
    except (InvalidOperation, TypeError, ValueError):
        return None
    return number if number.is_finite() else None


def _parse_grades(data, answers):
    """Validate the model's grading rows against the batch that was sent."""
    if not isinstance(data, dict):
        raise AIError("bad_response", client.error_message("bad_response"))
    raw_rows = data.get("g")
    if not isinstance(raw_rows, list):
        raw_rows = data.get("grades")
    if not isinstance(raw_rows, list):
        raise AIError("bad_response", client.error_message("bad_response"))
    by_id = {answer.pk: answer for answer in answers}
    rows, seen = [], set()
    for raw in raw_rows:
        if not isinstance(raw, dict):
            continue
        try:
            answer_id = int(raw.get("i", raw.get("id", raw.get("answer_id"))))
        except (TypeError, ValueError):
            continue
        if answer_id not in by_id or answer_id in seen:
            continue
        answer = by_id[answer_id]
        points = _as_decimal(raw.get("p", raw.get("points", raw.get("score"))))
        if points is None:
            continue
        max_points = Decimal(str(answer.question.points))
        points = max(Decimal("0"), min(max_points, points))
        points = points.quantize(GRADE_STEP, rounding=ROUND_HALF_UP)
        points = min(points, max_points)
        confidence = raw.get("c", raw.get("confidence"))
        if isinstance(confidence, bool):
            confidence = None
        else:
            try:
                confidence = int(float(confidence)) if confidence is not None else None
            except (TypeError, ValueError):
                confidence = None
        if confidence is not None:
            confidence = max(0, min(100, confidence))
        feedback = str(
            raw.get("f", raw.get("feedback", raw.get("comment", ""))) or ""
        ).strip()[:500]
        seen.add(answer_id)
        rows.append(
            {
                "answer_id": answer_id,
                "points": points,
                "feedback": feedback,
                "confidence": confidence,
            }
        )
    if not rows:
        raise AIError("bad_response", client.error_message("bad_response"))
    return rows


def _grade_batch(teacher, exam, answers):
    max_chars = max(200, int(getattr(settings, "AI_GRADE_ANSWER_MAX_CHARS", 1500)))
    items = [
        {
            "i": answer.pk,
            "q": str(answer.question.stem)[:500],
            "m": float(answer.question.points),
            "r": _rubric(answer.question)[:700],
            "a": _student_text(answer)[:max_chars],
        }
        for answer in answers
    ]
    user = build_grading_user(exam.title, items)
    data = _call(
        teacher,
        AIUsageLog.Kind.GRADE,
        exam,
        GRADING_SYSTEM,
        user,
        max_tokens=grading_max_tokens(len(items)),
        temperature=0.0,
    )
    return _parse_grades(data, answers)


def ai_grade_pending(exam, teacher):
    """Grade every pending answer of ``exam`` with AI, in small batches.

    Blank answers are scored zero locally without calling the model. File
    uploads stay in the teacher's manual queue. If a provider call fails midway
    the grades already obtained are still applied and the error is reported on
    the returned ``GradeOutcome`` — nothing is lost and nothing is retried in a
    loop.
    """
    outcome = GradeOutcome()
    try:
        _ensure_ready()
        _quota_check(teacher)
    except AIError as error:
        outcome.error_code = error.code
        outcome.error_message = error.user_message
        outcome.remaining_pending = _pending_queryset(exam).count()
        return outcome

    pending = list(
        _pending_queryset(exam)
        .select_related("question", "attempt")
        .order_by("attempt_id", "question__position", "question_id")
    )
    if not pending:
        return outcome

    blank_rows = defaultdict(list)
    candidates = defaultdict(list)
    attempts = {}
    for answer in pending:
        attempts[answer.attempt_id] = answer.attempt
        if answer.question.type == "upload" and answer.file:
            outcome.skipped_files += 1
            continue
        if not _student_text(answer):
            blank_rows[answer.attempt_id].append(
                {
                    "answer_id": answer.pk,
                    "points": Decimal("0"),
                    "feedback": "پاسخی برای این سؤال ثبت نشده است.",
                    "confidence": 100,
                }
            )
            continue
        candidates[answer.attempt_id].append(answer)

    batch_size = max(1, int(getattr(settings, "AI_GRADE_BATCH_SIZE", 6)))
    low_threshold = int(getattr(settings, "AI_LOW_CONFIDENCE", 60))
    ai_rows = defaultdict(list)

    for attempt_id, answers in candidates.items():
        for start in range(0, len(answers), batch_size):
            if outcome.error_code:
                break
            chunk = answers[start : start + batch_size]
            try:
                rows = _grade_batch(teacher, exam, chunk)
            except AIError as error:
                outcome.error_code = error.code
                outcome.error_message = error.user_message
                break
            ai_rows[attempt_id].extend(rows)
        if outcome.error_code:
            break

    touched = 0
    applied_ai = 0
    applied_blank = 0
    for attempt_id in set(blank_rows) | set(ai_rows):
        rows = blank_rows.get(attempt_id, []) + ai_rows.get(attempt_id, [])
        if not rows:
            continue
        try:
            _, applied = apply_ai_grades(attempts[attempt_id], rows)
        except ValidationError:  # attempt changed state concurrently — leave it for the teacher
            continue
        if not applied:
            continue
        touched += 1
        blank_count = len(blank_rows.get(attempt_id, []))
        applied_blank += min(applied, blank_count)
        applied_ai += max(0, applied - blank_count)
        for row in ai_rows.get(attempt_id, []):
            confidence = row.get("confidence")
            if confidence is None or confidence < low_threshold:
                outcome.low_confidence += 1

    outcome.attempts_touched = touched
    outcome.ai_graded = applied_ai
    outcome.blank_graded = applied_blank
    outcome.remaining_pending = _pending_queryset(exam).count()
    return outcome


def _pending_queryset(exam):
    return Answer.objects.filter(
        attempt__exam=exam,
        attempt__status__in=[Attempt.Status.SUBMITTED, Attempt.Status.GRADED],
        awarded_points__isnull=True,
    )
