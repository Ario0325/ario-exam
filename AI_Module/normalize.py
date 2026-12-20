"""Turn the model's compact JSON into builder questions the app already trusts.

Every generated question goes through ``build_payload`` — the same validator
the exam builder uses — so an AI question can never store a payload that a
hand-written question could not. Invalid or duplicate items are skipped and
counted instead of failing the whole batch.
"""

import math
import re
import uuid

from django.core.exceptions import ValidationError

from Questions_Module.payloads import build_payload

from .exceptions import AIError
from .prompts import GENERATION_TYPES, TYPE_LABELS

PERSIAN_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")

TYPE_ALIASES = {
    "single": "single",
    "mcq": "single",
    "multiple_choice": "single",
    "multi": "multi",
    "multiple": "multi",
    "multiple_select": "multi",
    "truefalse": "truefalse",
    "true_false": "truefalse",
    "tf": "truefalse",
    "boolean": "truefalse",
    "fill": "fill",
    "fill_blank": "fill",
    "blank": "fill",
    "numeric": "numeric",
    "number": "numeric",
    "numeric_answer": "numeric",
    "short": "short",
    "short_answer": "short",
    "essay": "essay",
    "descriptive": "essay",
    "long_answer": "essay",
    "matching": "matching",
    "match": "matching",
    "ordering": "ordering",
    "order": "ordering",
    "sequence": "ordering",
}

POINT_DEFAULT = 5


def _pick(raw, *keys, default=None):
    for key in keys:
        if key in raw and raw[key] is not None:
            return raw[key]
    return default


def _clean(value):
    if value is None or isinstance(value, bool):
        return ""
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, (int, float)):
        return str(value).strip()
    return ""


def _clip(text, limit):
    text = str(text or "").strip()
    return text[:limit].strip() if len(text) > limit else text


def _clamp_int(value, default, low, high):
    if value is None or isinstance(value, bool) or value == "":
        return default
    try:
        number = int(float(str(value).translate(PERSIAN_DIGITS).replace("٫", ".").replace(",", "")))
    except (TypeError, ValueError, OverflowError):
        return default
    return max(low, min(high, number))


def _as_number(value):
    if value is None or isinstance(value, bool):
        return None
    text = str(value).translate(PERSIAN_DIGITS).replace("٫", ".").replace(",", "").replace("٬", "").strip()
    if not text:
        return None
    try:
        number = float(text)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _as_bool(value):
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)) and value in (0, 1):
        return bool(value)
    if isinstance(value, str):
        text = value.strip().lower()
        if text in {"true", "1", "yes", "درست", "صحیح", "t"}:
            return True
        if text in {"false", "0", "no", "نادرست", "غلط", "f"}:
            return False
    return None


def _index_list(value):
    """Parse 1-based option indices from a number, string or list."""
    if value is None or isinstance(value, bool):
        return []
    if isinstance(value, (int, float)):
        return [int(value)]
    if isinstance(value, str):
        text = value.translate(PERSIAN_DIGITS)
        return [int(part) for part in re.findall(r"\d+", text)]
    if isinstance(value, list):
        result = []
        for item in value:
            result.extend(_index_list(item))
        return result
    return []


def _normalize_fill(raw):
    """Return a list of blanks, each a non-empty list of accepted answers."""
    if raw is None:
        return []
    if isinstance(raw, str):
        raw = [raw]
    if not isinstance(raw, list):
        return []
    if raw and all(isinstance(item, list) for item in raw):
        blanks = [
            [_clip(_clean(entry), 300) for entry in item if _clean(entry)]
            for item in raw
        ]
        return [blank for blank in blanks if blank]
    flat = [_clip(_clean(item), 300) for item in raw if _clean(item)]
    return [flat] if flat else []


def normalize_question(raw, *, default_points=POINT_DEFAULT):
    """Validate one compact AI question and return a builder-shaped dict."""
    if not isinstance(raw, dict):
        raise ValidationError("سؤال معتبر نیست.")
    raw_type = _clean(_pick(raw, "t", "type", default="")).lower()
    qtype = TYPE_ALIASES.get(raw_type, raw_type)
    if qtype not in GENERATION_TYPES:
        raise ValidationError("نوع سؤال پشتیبانی نمی‌شود.")

    stem = _clip(_clean(_pick(raw, "s", "stem", "q", "text")), 4000)
    if not stem:
        raise ValidationError("متن سؤال خالی است.")
    data = {
        "id": uuid.uuid4().hex,
        "type": qtype,
        "stem": stem,
        "topic": _clip(_clean(_pick(raw, "k", "topic")), 120),
        "points": _clamp_int(_pick(raw, "p", "points"), default_points, 1, 100),
        "explanation": _clip(_clean(_pick(raw, "e", "explanation")), 2000),
    }

    if qtype in {"single", "multi"}:
        raw_options = _pick(raw, "o", "options", "choices", default=[])
        if not isinstance(raw_options, list):
            raise ValidationError("گزینه‌های سؤال معتبر نیستند.")
        options, flags = [], []
        for option in raw_options:
            if isinstance(option, dict):
                text = _clip(
                    _clean(_pick(option, "text", "t", "label", "value", "v")), 1000
                )
                flagged = (
                    _as_bool(_pick(option, "correct", "ok", "is_correct", "c", default=False))
                    is True
                )
            else:
                text = _clip(_clean(option), 1000)
                flagged = False
            if text:
                options.append(text)
                flags.append(flagged)
        if len(options) < 2:
            raise ValidationError("سؤال گزینه‌ای باید حداقل دو گزینه داشته باشد.")
        if not any(flags):
            raw_correct = _pick(
                raw, "c", "correct", "correct_ids", "answer", default=None
            )
            if (
                isinstance(raw_correct, list)
                and raw_correct
                and all(isinstance(item, bool) for item in raw_correct)
            ):
                flags = [
                    bool(raw_correct[index]) if index < len(raw_correct) else False
                    for index in range(len(options))
                ]
            else:
                for index in _index_list(raw_correct):
                    if 1 <= index <= len(options):
                        flags[index - 1] = True
        hits = sum(1 for flag in flags if flag)
        if qtype == "single" and hits != 1:
            raise ValidationError("سؤال تک‌گزینه‌ای باید دقیقاً یک پاسخ درست داشته باشد.")
        if qtype == "multi" and hits < 1:
            raise ValidationError("سؤال چندگزینه‌ای باید حداقل یک پاسخ درست داشته باشد.")
        data["options"] = [
            {"text": text, "correct": flag}
            for text, flag in zip(options, flags, strict=True)
        ]

    elif qtype == "truefalse":
        answer = _as_bool(_pick(raw, "a", "answer", "correct", "value", default=None))
        if answer is None:
            raise ValidationError("پاسخ درست/نادرست مشخص نیست.")
        data["answer"] = answer

    elif qtype == "fill":
        accepts = _normalize_fill(
            _pick(raw, "ac", "accepts", "answer", "answers", default=None)
        )
        if not accepts:
            raise ValidationError("پاسخ جای خالی مشخص نیست.")
        data["accepts"] = accepts

    elif qtype == "numeric":
        value = _as_number(_pick(raw, "v", "value", "answer", "correct"))
        if value is None:
            raise ValidationError("مقدار درست سؤال عددی مشخص نیست.")
        tolerance = _as_number(_pick(raw, "tol", "tolerance", default=0)) or 0.0
        data["value"] = value
        data["tolerance"] = abs(tolerance)
        data["unit"] = _clip(_clean(_pick(raw, "u", "unit")), 30)

    elif qtype == "short":
        raw_accepts = _pick(raw, "ac", "accepts", "answer", "answers", default=[])
        entries = raw_accepts if isinstance(raw_accepts, list) else [raw_accepts]
        data["accepts"] = [
            _clip(_clean(entry), 300) for entry in entries if _clean(entry)
        ]

    elif qtype == "essay":
        data["guide"] = _clip(_clean(_pick(raw, "g", "guide", "rubric")), 1500)
        data["min_words"] = _clamp_int(_pick(raw, "mw", "min_words"), 0, 0, 5000)

    elif qtype == "matching":
        raw_pairs = _pick(raw, "pr", "pairs", default=[])
        if not isinstance(raw_pairs, list):
            raise ValidationError("جفت‌های تطبیق معتبر نیستند.")
        pairs = []
        for pair in raw_pairs:
            if not isinstance(pair, dict):
                continue
            left = _clip(_clean(_pick(pair, "l", "left")), 500)
            right = _clip(_clean(_pick(pair, "r", "right")), 500)
            if left and right:
                pairs.append({"left": left, "right": right})
        if len(pairs) < 2:
            raise ValidationError("سؤال تطبیق باید حداقل دو جفت داشته باشد.")
        data["pairs"] = pairs

    elif qtype == "ordering":
        raw_items = _pick(raw, "it", "items", "order", default=[])
        if not isinstance(raw_items, list):
            raise ValidationError("آیتم‌های مرتب‌سازی معتبر نیستند.")
        items = [_clip(_clean(item), 500) for item in raw_items if _clean(item)]
        if len(items) < 2:
            raise ValidationError("سؤال مرتب‌سازی باید حداقل دو آیتم داشته باشد.")
        data["items"] = items

    # Single source of truth: the same validator the builder uses.
    build_payload(data)
    return data


def extract_generated(data, *, count, default_points=POINT_DEFAULT):
    """Pull a title, description and up to ``count`` valid questions out of ``data``."""
    if not isinstance(data, dict):
        raise AIError("bad_response", "پاسخ هوش مصنوعی ساختار درستی نداشت؛ دوباره تلاش کن.")
    raw_questions = _pick(data, "questions", "items", "qs", default=None)
    if not isinstance(raw_questions, list):
        raise AIError("bad_response", "پاسخ هوش مصنوعی ساختار درستی نداشت؛ دوباره تلاش کن.")

    title = _clip(_clean(_pick(data, "title", "t")), 180)
    description = _clip(_clean(_pick(data, "description", "desc", "d")), 600)
    questions, skipped, seen = [], 0, set()
    for raw in raw_questions:
        if len(questions) >= count:
            break
        try:
            question = normalize_question(raw, default_points=default_points)
        except ValidationError:
            skipped += 1
            continue
        fingerprint = re.sub(r"\s+", " ", question["stem"]).strip().lower()
        if fingerprint in seen:
            skipped += 1
            continue
        seen.add(fingerprint)
        questions.append(question)
    if not questions:
        raise AIError(
            "bad_response",
            "هوش مصنوعی سؤال معتبری تولید نکرد؛ درخواست را دقیق‌تر بنویس و دوباره تلاش کن.",
        )
    return {
        "title": title,
        "description": description,
        "questions": questions,
        "skipped": skipped,
    }


def answer_summary(data):
    """Short human-readable answer line for the preview page."""
    qtype = data.get("type")
    if qtype in {"single", "multi"}:
        return "، ".join(
            option["text"] for option in data.get("options", []) if option.get("correct")
        )
    if qtype == "truefalse":
        return "درست" if data.get("answer") else "نادرست"
    if qtype == "fill":
        return " | ".join("، ".join(blank) for blank in data.get("accepts", []))
    if qtype == "numeric":
        text = str(data.get("value", ""))
        if data.get("tolerance"):
            text += f" ± {data['tolerance']}"
        unit = data.get("unit") or ""
        return f"{text} {unit}".strip()
    if qtype == "short":
        return "، ".join(data.get("accepts", []))
    if qtype == "essay":
        return data.get("guide", "")
    if qtype == "matching":
        return "؛ ".join(
            f"{pair['left']} ← {pair['right']}" for pair in data.get("pairs", [])
        )
    if qtype == "ordering":
        return " ← ".join(data.get("items", []))
    return ""


def type_label(qtype):
    return TYPE_LABELS.get(qtype, qtype)
