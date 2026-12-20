"""Answer normalization and automatic grading."""

import math
from decimal import Decimal

from .payloads import MANUAL_TYPES

PERSIAN_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")


def normalize(value):
    if value is None:
        return ""
    text = str(value).translate(PERSIAN_DIGITS)
    text = text.replace("ي", "ی").replace("ك", "ک").replace("‌", " ")
    return " ".join(text.strip().lower().split())


def _as_float(value):
    try:
        number = float(normalize(value).replace("٫", ".").replace(",", ""))
    except (TypeError, ValueError, AttributeError):
        return None
    return number if math.isfinite(number) else None


def is_empty_response(response):
    """True when the student gave nothing gradable.

    Public because the attempt service counts answers with the same rule, so
    ``require_all`` and the grader can never disagree about what counts as
    "answered".
    """
    if response is None:
        return True
    if isinstance(response, str):
        return not response.strip()
    if isinstance(response, (list, tuple, dict)):
        return len(response) == 0
    return False


def _partial_credit(question, values, expected):
    """Fractional points for ordered/matching answers.

    One point per item sitting in the right slot, so a near-miss is not graded
    the same as a blank. ``is_correct`` still means "fully correct".
    """
    total = len(expected)
    if not total:
        return False, Decimal("0")
    hits = sum(1 for got, want in zip(values, expected, strict=False) if str(got) == str(want))
    full = Decimal(str(question.points))
    points = (full * hits / total).quantize(Decimal("0.01"))
    return hits == total, min(points, full)


def grade_question(question, response):
    """Return ``(is_correct, earned_points)``.

    ``is_correct`` is ``None`` when a human must review the answer.
    """
    qtype = question.type
    key = question.answer_key or {}

    if is_empty_response(response):
        if qtype in MANUAL_TYPES or (qtype == "short" and not key.get("accepts")):
            # Nothing to score automatically: a human has to see it.
            return None, None
        return False, Decimal("0")

    if qtype == "single":
        correct = str(response) == str(key.get("correct_id"))
        return correct, question.points if correct else Decimal("0")

    if qtype == "multi":
        selected = {str(item) for item in response} if isinstance(response, list) else set()
        correct = {str(item) for item in key.get("correct_ids", [])}
        correct_order = selected == correct
        return correct_order, question.points if correct_order else Decimal("0")

    if qtype == "truefalse":
        answer = response
        if isinstance(answer, str):
            answer = answer.strip().lower() in {"true", "1", "درست"}
        correct = bool(answer) == bool(key.get("value"))
        return correct, question.points if correct else Decimal("0")

    if qtype == "fill":
        values = response if isinstance(response, list) else [response]
        accepted = key.get("accepts", [])
        if len(values) != len(accepted):
            return False, Decimal("0")
        correct = all(
            normalize(value) in {normalize(item) for item in options}
            for value, options in zip(values, accepted, strict=False)
        )
        return correct, question.points if correct else Decimal("0")

    if qtype == "numeric":
        value = _as_float(response)
        if value is None:
            return False, Decimal("0")
        target = float(key.get("value", 0))
        tolerance = abs(float(key.get("tolerance", 0)))
        correct = abs(value - target) <= tolerance
        return correct, question.points if correct else Decimal("0")

    if qtype == "short":
        accepts = key.get("accepts") or []
        if not accepts:
            return None, None
        correct = normalize(response) in {normalize(item) for item in accepts}
        return correct, question.points if correct else Decimal("0")

    if qtype == "matching":
        values = [str(item) for item in response] if isinstance(response, list) else []
        return _partial_credit(question, values, list(key.get("right_ids", [])))

    if qtype == "ordering":
        values = [str(item) for item in response] if isinstance(response, list) else []
        return _partial_credit(question, values, list(key.get("order", [])))

    return None, None
