"""Shared helpers and constants for the teacher-facing exam views."""

import json
import re
import uuid

from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404, redirect
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme

from Core_Module.templatetags.ario import jalali
from Exams_Module.models import Exam
from Questions_Module.payloads import build_payload, to_builder_question

try:
    import jdatetime
except ImportError:  # pragma: no cover
    jdatetime = None


RESULTS_PAGE_SIZE = 10


REVIEW_PAGE_SIZE = 10


PUBLISH_AUDIENCE_LIMIT = 200


PERSIAN_DIGITS_TO_LATIN = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")


UNTITLED_STEM = "سؤال بدون متن"


def _owned_exam(user, slug):
    return get_object_or_404(Exam, slug=slug, teacher=user)


def _answer_text(answer):
    """Readable text for a manual answer; empty means the student skipped it."""
    if answer.file:
        return "فایل پاسخ بارگذاری شده است."
    response = answer.response
    if isinstance(response, str):
        return response.strip()
    if isinstance(response, dict):
        for value in response.values():
            if isinstance(value, str) and value.strip():
                return value.strip()
    return ""


def _jalali_text(value):
    """Jalali timestamp with Latin digits, so Excel can sort and subtract it."""
    if not value:
        return ""
    if timezone.is_aware(value):
        value = timezone.localtime(value).replace(tzinfo=None)
    if jdatetime is None:  # pragma: no cover
        return value.strftime("%Y/%m/%d %H:%M")
    return jdatetime.datetime.fromgregorian(datetime=value).strftime("%Y/%m/%d %H:%M")


def _jalali_clock(value):
    if not value:
        return ""
    local = timezone.localtime(value)
    if jdatetime is None:  # pragma: no cover
        return local.strftime("%H:%M")
    return jdatetime.datetime.fromgregorian(datetime=local.replace(tzinfo=None)).strftime("%H:%M")


def _clean_access_code(value):
    return re.sub(r"[^A-Za-z0-9]", "", str(value or "")).upper()[:12]


def _pass_percent_from_settings(settings):
    raw = settings.get("passScore", 10)
    text = str(raw).translate(PERSIAN_DIGITS_TO_LATIN).replace("٫", ".").strip()
    try:
        value = float(text)
    except (TypeError, ValueError):
        value = 10.0
    return max(0, min(100, round(value * 5)))


def _axis_date(day):
    """Chart-axis label: '۱۵ آبان' instead of an English month name."""
    return jalali(day, "%d %B")


def _parse_jalali(value):
    """'۱۴۰۴/۰۸/۲۰ ۰۹:۳۰' (Persian or Latin digits) -> aware datetime, or None."""
    text = str(value or "").translate(PERSIAN_DIGITS_TO_LATIN).strip()
    text = text.replace("،", ",").replace("٬", ",").replace("٫", ".")
    text = text.replace("-", "/").replace(".", "/").replace("T", " ")
    text = " ".join(text.split())
    if not text:
        return None
    if jdatetime is None:  # pragma: no cover
        raise ValidationError("تبدیل تاریخ جلالی در این نصب پشتیبانی نمی‌شود.")
    try:
        parsed = jdatetime.datetime.strptime(text, "%Y/%m/%d %H:%M")
    except ValueError as error:
        raise ValidationError(
            f"قالب تاریخ «{value}» درست نیست؛ نمونه‌ی درست: ۱۴۰۴/۰۸/۲۰ ۰۹:۳۰"
        ) from error
    return timezone.make_aware(parsed.togregorian())


def _plain_decimal(value):
    """Fixed-score text for Excel: 3.00 -> 3, 12.50 -> 12.5."""
    text = f"{value or 0:.2f}"
    return text.rstrip("0").rstrip(".") or "0"


def _as_int(value, default, low, high):
    """Read an integer out of untrusted JSON without ever raising."""
    if isinstance(value, bool) or value in (None, ""):
        return default
    try:
        number = int(float(value))
    except (TypeError, ValueError, OverflowError):
        number = default
    return max(low, min(high, number))


def _clean_text(value):
    """Only accept real strings from untrusted JSON; anything else is blank."""
    return value.strip() if isinstance(value, str) else ""


def _signature(type_, stem, topic, points, payload, answer_key, explanation):
    def dump(value):
        try:
            return json.dumps(value, sort_keys=True, ensure_ascii=False, default=str)
        except TypeError:
            return repr(value)

    return (type_, stem, topic, int(points), dump(payload), dump(answer_key), explanation)


def _question_signature(question):
    return _signature(
        question.type,
        question.stem,
        question.topic,
        question.points,
        question.payload,
        question.answer_key,
        question.explanation,
    )


def _planned_questions(raw_questions, draft=False):
    """Normalize the builder payload into rows we can compare and store.

    Validation stays inside ``build_payload`` so a bad question keeps failing
    with the same Persian message the builder already shows.

    With ``draft`` the autosave is allowed to meet a half-typed question — an
    option with no text yet is the normal state of the editor, not an error.
    Such a question is collected in ``skipped`` instead of rejecting the whole
    save, so the caller can leave its stored twin untouched rather than
    deleting it as removed.
    """
    planned = []
    skipped = []
    seen = set()
    for position, raw in enumerate(raw_questions, start=1):
        if not isinstance(raw, dict):
            raise ValidationError("سؤال‌ها معتبر نیستند.")
        client_id = str(raw.get("id") or uuid.uuid4().hex)[:64]
        while client_id in seen:
            client_id = uuid.uuid4().hex[:64]
        seen.add(client_id)
        try:
            payload_data, answer_key = build_payload(raw)
        except ValidationError:
            if not draft:
                raise
            skipped.append(client_id)
            continue
        stem = _clean_text(raw.get("stem")) or UNTITLED_STEM
        planned.append(
            {
                "client_id": client_id,
                "stem": stem,
                "type": raw.get("type"),
                "topic": _clean_text(raw.get("topic")),
                "points": _as_int(raw.get("points"), 5, 1, 100),
                "position": position,
                "payload": payload_data,
                "answer_key": answer_key,
                "explanation": _clean_text(raw.get("explanation")),
            }
        )
    return planned, skipped


def _exam_payload(exam):
    settings = {
        "subject": exam.subject,
        "level": exam.level,
        "duration": exam.duration_minutes,
        "attempts": str(exam.attempts_allowed),
        "shuffle": exam.shuffle_questions,
        "shuffleOptions": exam.shuffle_options,
        "showAnswers": exam.show_answers,
        "requireAll": exam.require_all,
        "description": exam.description,
        "startsAt": _jalali_text(exam.starts_at),
        "endsAt": _jalali_text(exam.ends_at),
        "passScore": exam.pass_score_20,
        "wrongPenalty": exam.wrong_penalty,
        "isPrivate": exam.is_private,
        "accessCode": exam.access_code,
        "integrity": exam.integrity_monitor,
    }
    return {
        "exam_id": exam.pk,
        "revision": exam.revision,
        "draft_id": str(exam.draft_id) if exam.draft_id else None,
        "title": exam.title,
        "published": exam.status == Exam.Status.PUBLISHED,
        "settings": settings,
        "questions": [to_builder_question(question) for question in exam.questions.all()],
    }


def _redirect_back(request, fallback):
    target = request.POST.get("next") or ""
    if target and url_has_allowed_host_and_scheme(
        target, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        return redirect(target)
    return redirect(fallback)
