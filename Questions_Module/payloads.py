"""Validation and normalization for the ten question types.

The builder sends a flat, JS-friendly dict. We split it into:

* ``payload`` — everything the student is allowed to see.
* ``answer_key`` — never serialized to a student session.
"""

import math

from django.core.exceptions import ValidationError

QUESTION_TYPES = {
    "single",
    "multi",
    "truefalse",
    "fill",
    "numeric",
    "short",
    "essay",
    "matching",
    "ordering",
    "upload",
}

MANUAL_TYPES = {"essay", "upload"}

#: Extensions a student may ever upload. The teacher picks a subset of this
#: list per question, so a crafted payload (or an old database row) can never
#: allow an active type such as ``html``, ``svg`` or ``js`` to be stored.
UPLOAD_EXT_WHITELIST = frozenset(
    {
        "pdf",
        "doc",
        "docx",
        "txt",
        "rtf",
        "odt",
        "xls",
        "xlsx",
        "ppt",
        "pptx",
        "jpg",
        "jpeg",
        "png",
        "webp",
        "gif",
        "mp3",
        "m4a",
        "wav",
        "mp4",
        "zip",
        "rar",
        "7z",
    }
)


def _text(value, field, required=True):
    if value is None:
        value = ""
    if not isinstance(value, str):
        raise ValidationError(f"«{field}» باید متن باشد.")
    value = value.strip()
    if required and not value:
        raise ValidationError(f"«{field}» نمی‌تواند خالی باشد.")
    return value


def _int(value, field, default, low, high):
    """Read an integer from untrusted JSON, clamped to ``low..high``."""
    if value in (None, "") or isinstance(value, bool):
        return default
    try:
        number = int(float(str(value).replace("٫", ".").replace(",", "")))
    except (TypeError, ValueError, OverflowError) as error:
        raise ValidationError(f"«{field}» باید عدد باشد.") from error
    return max(low, min(high, number))


def _options(raw_options, question_type):
    if not isinstance(raw_options, list):
        raise ValidationError("گزینه‌های سؤال معتبر نیستند.")
    options = []
    for index, option in enumerate(raw_options, start=1):
        text = _text(option.get("text") if isinstance(option, dict) else option, "متن گزینه")
        options.append({"id": f"o{index}", "text": text})
    if len(options) < 2:
        raise ValidationError("سؤال گزینه‌ای باید حداقل دو گزینه داشته باشد.")
    correct = [
        f"o{index}"
        for index, option in enumerate(raw_options, start=1)
        if isinstance(option, dict) and option.get("correct")
    ]
    if question_type == "single" and len(correct) != 1:
        raise ValidationError("سؤال تک‌گزینه‌ای باید دقیقاً یک پاسخ درست داشته باشد.")
    if question_type == "multi" and not correct:
        raise ValidationError("سؤال چندگزینه‌ای باید حداقل یک پاسخ درست داشته باشد.")
    return options, correct


def _string_list(value, field, allow_empty=False):
    if not isinstance(value, list):
        value = [value] if value not in (None, "") else []
    result = [str(item).strip() for item in value if str(item).strip()]
    if not result and not allow_empty:
        raise ValidationError(f"«{field}» باید حداقل یک مقدار داشته باشد.")
    return result


def _float(value, field):
    try:
        number = float(str(value).replace("٫", ".").replace(",", ""))
    except (TypeError, ValueError) as error:
        raise ValidationError(f"«{field}» باید عدد باشد.") from error
    if not math.isfinite(number):
        raise ValidationError(f"«{field}» باید عدد باشد.")
    return number


def build_payload(data):
    """Return ``(payload, answer_key)`` from a builder question dict."""
    question_type = data.get("type")
    if question_type not in QUESTION_TYPES:
        raise ValidationError("نوع سؤال پشتیبانی نمی‌شود.")

    payload = {}
    answer_key = {}

    if question_type in {"single", "multi"}:
        options, correct = _options(data.get("options"), question_type)
        payload = {"options": options}
        answer_key = (
            {"correct_id": correct[0]}
            if question_type == "single"
            else {"correct_ids": correct}
        )

    elif question_type == "truefalse":
        correct = data.get("answer", data.get("correct"))
        if isinstance(correct, str):
            correct = correct.strip().lower() in {"true", "1", "yes", "درست"}
        if not isinstance(correct, bool):
            raise ValidationError("پاسخ درست/نادرست را مشخص کنید.")
        payload = {"labels": ["درست", "نادرست"]}
        answer_key = {"value": correct}

    elif question_type == "fill":
        accepts = data.get("accepts")
        if accepts and isinstance(accepts, list) and any(
            isinstance(item, list) for item in accepts
        ):
            blanks = [_string_list(item, "پاسخ جای خالی") for item in accepts]
        else:
            blanks = [_string_list(accepts, "پاسخ جای خالی")]
        payload = {"blanks": len(blanks)}
        answer_key = {"accepts": blanks}

    elif question_type == "numeric":
        payload = {"unit": _text(data.get("unit"), "واحد", required=False)}
        answer_key = {
            "value": _float(data.get("value"), "مقدار درست"),
            "tolerance": abs(_float(data.get("tolerance") or 0, "تلورانس")),
        }

    elif question_type == "short":
        accepts = _string_list(data.get("accepts"), "پاسخ‌های قابل‌قبول", allow_empty=True)
        payload = {"max_length": _int(data.get("max_length"), "حداکثر طول", 300, 10, 2000)}
        answer_key = {"accepts": accepts} if accepts else {}

    elif question_type == "essay":
        payload = {
            "guide": _text(data.get("guide"), "راهنمای تصحیح", required=False),
            "min_words": _int(data.get("min_words"), "حداقل کلمه", 0, 0, 5000),
        }
        answer_key = {}

    elif question_type == "matching":
        pairs = data.get("pairs") or []
        if not isinstance(pairs, list) or len(pairs) < 2:
            raise ValidationError("سؤال تطبیق باید حداقل دو جفت داشته باشد.")
        left, right, right_ids = [], [], []
        for index, pair in enumerate(pairs, start=1):
            left_text = _text(pair.get("left") if isinstance(pair, dict) else "", "ستون راست")
            right_text = _text(pair.get("right") if isinstance(pair, dict) else "", "ستون چپ")
            left.append({"id": f"l{index}", "text": left_text})
            right.append({"id": f"r{index}", "text": right_text})
            right_ids.append(f"r{index}")
        payload = {"left": left, "right": right}
        answer_key = {"right_ids": right_ids}

    elif question_type == "ordering":
        items = data.get("items")
        items = _string_list(items, "آیتم‌های مرتب‌سازی")
        if len(items) < 2:
            raise ValidationError("سؤال مرتب‌سازی باید حداقل دو آیتم داشته باشد.")
        payload = {
            "items": [
                {"id": f"i{index}", "text": text}
                for index, text in enumerate(items, start=1)
            ]
        }
        answer_key = {"order": [f"i{index}" for index in range(1, len(items) + 1)]}

    elif question_type == "upload":
        raw_exts = _string_list(
            data.get("exts") or ["pdf", "jpg", "png"], "پسوندهای مجاز"
        )
        exts = []
        for raw_ext in raw_exts:
            cleaned = raw_ext.lower().strip().lstrip(".")
            if cleaned not in UPLOAD_EXT_WHITELIST:
                raise ValidationError(
                    f"پسوند «{raw_ext}» برای بارگذاری فایل مجاز نیست."
                )
            if cleaned not in exts:
                exts.append(cleaned)
        payload = {
            "exts": exts,
            "max_size_mb": _int(
                data.get("maxSize") or data.get("max_size_mb"), "حداکثر حجم", 10, 1, 20
            ),
        }
        answer_key = {}

    return payload, answer_key


def validate_question(question_type, payload, answer_key):
    """Light validation used by ``Question.clean`` for admin/seed data."""
    if question_type not in QUESTION_TYPES:
        raise ValidationError("نوع سؤال پشتیبانی نمی‌شود.")
    if not isinstance(payload, dict) or not isinstance(answer_key, dict):
        raise ValidationError("داده‌های سؤال معتبر نیستند.")
    if question_type in {"single", "multi"}:
        options = payload.get("options") or []
        if len(options) < 2:
            raise ValidationError("سؤال گزینه‌ای باید حداقل دو گزینه داشته باشد.")
        if question_type == "single" and not answer_key.get("correct_id"):
            raise ValidationError("پاسخ درست سؤال تک‌گزینه‌ای مشخص نیست.")
        if question_type == "multi" and not answer_key.get("correct_ids"):
            raise ValidationError("پاسخ درست سؤال چندگزینه‌ای مشخص نیست.")
    elif question_type == "numeric" and "value" not in answer_key:
        raise ValidationError("مقدار درست سؤال عددی مشخص نیست.")
    elif question_type == "matching" and not answer_key.get("right_ids"):
        raise ValidationError("کلید تطبیق مشخص نیست.")
    elif question_type == "ordering" and not answer_key.get("order"):
        raise ValidationError("ترتیب درست مشخص نیست.")


def to_builder_question(question, client_id=None):
    """Serialize a stored question back into the builder's flat shape."""
    payload = question.payload or {}
    key = question.answer_key or {}
    data = {
        "id": client_id or question.client_id,
        "type": question.type,
        "stem": question.stem,
        "topic": question.topic,
        "points": question.points,
        "explanation": question.explanation,
    }
    if question.type in {"single", "multi"}:
        correct = key.get("correct_ids") or ([key["correct_id"]] if key.get("correct_id") else [])
        data["options"] = [
            {"text": option["text"], "correct": option["id"] in correct}
            for option in payload.get("options", [])
        ]
    elif question.type == "truefalse":
        data["answer"] = bool(key.get("value"))
    elif question.type == "fill":
        accepts = key.get("accepts") or []
        data["accepts"] = accepts[0] if len(accepts) == 1 else accepts
    elif question.type == "numeric":
        data.update(
            {
                "value": key.get("value"),
                "tolerance": key.get("tolerance", 0),
                "unit": payload.get("unit", ""),
            }
        )
    elif question.type == "short":
        data["accepts"] = key.get("accepts", [])
    elif question.type == "essay":
        data["guide"] = payload.get("guide", "")
        data["min_words"] = payload.get("min_words", 0)
    elif question.type == "matching":
        right = {item["id"]: item["text"] for item in payload.get("right", [])}
        data["pairs"] = [
            {"left": item["text"], "right": right.get(key.get("right_ids", [])[index], "")}
            for index, item in enumerate(payload.get("left", []))
        ]
    elif question.type == "ordering":
        items = {item["id"]: item["text"] for item in payload.get("items", [])}
        data["items"] = [items.get(item_id, "") for item_id in key.get("order", [])]
    elif question.type == "upload":
        data["exts"] = payload.get("exts", [])
        data["maxSize"] = payload.get("max_size_mb", 10)
    return data
