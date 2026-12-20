"""Excel-friendly CSV import for the personal question bank.

Every row is normalized into the same flat shape the builder sends and then
validated by ``build_payload`` so CSV questions obey exactly the same rules as
hand-written ones.
"""

import csv
import io
import math

from django.core.exceptions import ValidationError

from .payloads import QUESTION_TYPES, build_payload

MAX_ROWS = 100

HEADERS = [
    "type",
    "stem",
    "topic",
    "points",
    "options",
    "correct",
    "accepts",
    "value",
    "tolerance",
    "unit",
    "pairs",
    "items",
    "explanation",
    "guide",
    "min_words",
    "exts",
    "max_size",
]

TYPE_ALIASES = {
    "single": "single",
    "تکگزینه": "single",
    "تکگزینهای": "single",
    "multi": "multi",
    "چندگزینهای": "multi",
    "truefalse": "truefalse",
    "درستنادرست": "truefalse",
    "درستغلط": "truefalse",
    "صحیحغلط": "truefalse",
    "fill": "fill",
    "جایخالی": "fill",
    "جاخالی": "fill",
    "numeric": "numeric",
    "عددی": "numeric",
    "عددى": "numeric",
    "short": "short",
    "پاسخکوتاه": "short",
    "کوتاه": "short",
    "essay": "essay",
    "تشریحی": "essay",
    "انشایی": "essay",
    "matching": "matching",
    "تطبیق": "matching",
    "تطبیقدادن": "matching",
    "ordering": "ordering",
    "مرتبسازی": "ordering",
    "upload": "upload",
    "بارگذاریفایل": "upload",
    "بارگذاری": "upload",
    "آپلود": "upload",
}

PERSIAN_DIGITS_TO_LATIN = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")


def _clean(value):
    return str(value or "").strip()


def _key(value):
    return _clean(value).lower().replace(" ", "").replace("-", "").replace("_", "").replace("/", "").replace("\u200c", "")


def resolve_type(value):
    raw = _clean(value)
    if raw.lower() in QUESTION_TYPES:
        return raw.lower()
    return TYPE_ALIASES.get(_key(value), "")


def _split(value, sep="|"):
    return [part.strip() for part in _clean(value).split(sep) if part.strip()]


def _number(value, field, required=False):
    text = _clean(value).translate(PERSIAN_DIGITS_TO_LATIN).replace("٫", ".").replace(",", "")
    if not text:
        if required:
            raise ValidationError(f"«{field}» نمی‌تواند خالی باشد.")
        return None
    try:
        number = float(text)
    except ValueError as error:
        raise ValidationError(f"«{field}» باید عدد باشد.") from error
    if not math.isfinite(number):
        raise ValidationError(f"«{field}» باید عدد باشد.")
    return number


def _bool(value):
    token = _key(value)
    if token in {"true", "1", "yes", "درست", "صحیح", "بله"}:
        return True
    if token in {"false", "0", "no", "نادرست", "غلط", "خیر"}:
        return False
    raise ValidationError("پاسخ درست/نادرست باید یکی از «درست» یا «نادرست» باشد.")


def _pick_option(token, options):
    """Turn a 1-based index or the exact option text into a 0-based index."""
    token = _clean(token)
    if not token:
        return None
    latin = token.translate(PERSIAN_DIGITS_TO_LATIN)
    if latin.isdigit():
        index = int(latin) - 1
        return index if 0 <= index < len(options) else None
    for index, text in enumerate(options):
        if text == token:
            return index
    return None


def _build_raw(row):
    question_type = resolve_type(row.get("type"))
    if not question_type:
        raise ValidationError(
            f"نوع سؤال «{_clean(row.get('type')) or 'خالی'}» شناخته نشد."
        )
    stem = _clean(row.get("stem"))
    if not stem:
        raise ValidationError("«متن سؤال» نمی‌تواند خالی باشد.")
    topic = _clean(row.get("topic"))[:120]
    points = _number(row.get("points"), "امتیاز")
    points = int(points) if points is not None else 5
    if points < 1 or points > 100:
        raise ValidationError("«امتیاز» باید بین ۱ تا ۱۰۰ باشد.")

    raw = {
        "type": question_type,
        "stem": stem,
        "topic": topic,
        "points": points,
        "explanation": _clean(row.get("explanation")),
    }

    if question_type in {"single", "multi"}:
        options = _split(row.get("options"))
        if len(options) < 2:
            raise ValidationError("سؤال گزینه‌ای باید حداقل دو گزینه داشته باشد (با | جدا شوند).")
        correct_tokens = _split(row.get("correct"))
        if not correct_tokens:
            raise ValidationError("ستون «correct» باید شماره یا متن گزینه‌ی درست را داشته باشد.")
        correct_indexes = set()
        for token in correct_tokens:
            index = _pick_option(token, options)
            if index is None:
                raise ValidationError(f"گزینه‌ی درست «{token}» در ستون options پیدا نشد.")
            correct_indexes.add(index)
        if question_type == "single" and len(correct_indexes) != 1:
            raise ValidationError("سؤال تک‌گزینه‌ای باید دقیقاً یک پاسخ درست داشته باشد.")
        raw["options"] = [
            {"text": text, "correct": index in correct_indexes}
            for index, text in enumerate(options)
        ]

    elif question_type == "truefalse":
        raw["answer"] = _bool(row.get("correct"))

    elif question_type == "fill":
        cell = _clean(row.get("accepts"))
        if not cell:
            raise ValidationError("ستون «accepts» باید پاسخ جای خالی را داشته باشد.")
        if "||" in cell:
            raw["accepts"] = [_split(part) for part in cell.split("||")]
        else:
            raw["accepts"] = _split(cell)

    elif question_type == "numeric":
        raw["value"] = _number(row.get("value"), "مقدار درست", required=True)
        tolerance = _number(row.get("tolerance"), "تلورانس")
        raw["tolerance"] = abs(tolerance or 0)
        raw["unit"] = _clean(row.get("unit"))

    elif question_type == "short":
        raw["accepts"] = _split(row.get("accepts"))
        if not raw["accepts"]:
            raise ValidationError("ستون «accepts» باید حداقل یک پاسخ قابل‌قبول داشته باشد.")

    elif question_type == "essay":
        raw["guide"] = _clean(row.get("guide"))
        words = _number(row.get("min_words"), "حداقل کلمه")
        raw["min_words"] = int(words) if words else 0

    elif question_type == "matching":
        pairs = []
        for chunk in _split(row.get("pairs")):
            for separator in ("=>", "->", "←", ":"):
                if separator in chunk:
                    left, right = chunk.split(separator, 1)
                    pairs.append({"left": left.strip(), "right": right.strip()})
                    break
            else:
                raise ValidationError(
                    f"جفت «{chunk}» درست نیست؛ هر جفت را به شکل «راست=>چپ» بنویس."
                )
        if len(pairs) < 2:
            raise ValidationError("سؤال تطبیق باید حداقل دو جفت داشته باشد (با | جدا شوند).")
        raw["pairs"] = pairs

    elif question_type == "ordering":
        raw["items"] = _split(row.get("items"))
        if len(raw["items"]) < 2:
            raise ValidationError("سؤال مرتب‌سازی باید حداقل دو آیتم داشته باشد (با | جدا شوند).")

    elif question_type == "upload":
        cell = _clean(row.get("exts"))
        exts = _split(cell, ",") if cell and "|" not in cell else _split(cell)
        if not exts:
            exts = ["pdf", "jpg", "png"]
        raw["exts"] = exts
        size = _number(row.get("max_size"), "حداکثر حجم")
        raw["maxSize"] = int(size) if size else 10

    payload, answer_key = build_payload(raw)
    return raw, payload, answer_key


def _detect_delimiter(sample):
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
        return dialect.delimiter
    except csv.Error:
        return ","


def decode_csv(data):
    for encoding in ("utf-8-sig", "utf-8", "cp1256"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def parse_csv(text):
    """Return ``(valid, errors)`` where valid items hold raw + built payload."""
    text = (text or "").lstrip("\ufeff")
    if not text.strip():
        return [], [{"row": 0, "message": "فایل خالی است."}]
    sample = text[:4096]
    delimiter = _detect_delimiter(sample)
    reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)
    if not reader.fieldnames:
        return [], [{"row": 0, "message": "ردیف عنوان‌ها در فایل پیدا نشد."}]
    field_map = {}
    for name in reader.fieldnames:
        if name is None:
            continue
        field_map[name.strip().lstrip("\ufeff").lower()] = name
    if "type" not in field_map or "stem" not in field_map:
        return [], [
            {
                "row": 0,
                "message": "فایل باید حداقل ستون‌های type و stem را داشته باشد؛ قالب نمونه را دانلود و تکمیل کن.",
            }
        ]

    valid, errors = [], []
    for index, raw_row in enumerate(reader, start=2):
        row = {
            key: raw_row.get(original, "")
            for key, original in field_map.items()
        }
        if not any(_clean(value) for value in row.values()):
            continue
        if len(valid) + len(errors) >= MAX_ROWS:
            errors.append({"row": index, "message": f"حداکثر {MAX_ROWS} سؤال در هر فایل مجاز است."})
            break
        try:
            raw, payload, answer_key = _build_raw(row)
        except ValidationError as error:
            message = error.messages[0] if error.messages else str(error)
            errors.append({"row": index, "message": message})
            continue
        valid.append({"raw": raw, "payload": payload, "answer_key": answer_key})
    return valid, errors


def template_csv():
    """A ready-to-fill sample file; every row imports cleanly as-is."""
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(HEADERS)
    rows = [
        {
            "type": "single",
            "stem": "پایتخت ایران کدام شهر است؟",
            "topic": "جغرافیا",
            "points": "5",
            "options": "تهران|اصفهان|شیراز|تبریز",
            "correct": "1",
            "explanation": "تهران از سال ۱۷۸۶ پایتخت ایران است.",
        },
        {
            "type": "multi",
            "stem": "کدام اعداد زوج هستند؟",
            "topic": "ریاضی",
            "points": "5",
            "options": "۲|۳|۴|۵",
            "correct": "1|3",
        },
        {
            "type": "truefalse",
            "stem": "آب در فشار یک اتمسفر در دمای ۱۰۰ درجه می‌جوشد.",
            "topic": "فیزیک",
            "points": "3",
            "correct": "درست",
        },
        {
            "type": "fill",
            "stem": "پایتخت فرانسه ___ است.",
            "topic": "جغرافیا",
            "points": "4",
            "accepts": "پاریس|Paris",
        },
        {
            "type": "numeric",
            "stem": "حاصل ۱۲×۸ چند است؟",
            "topic": "ریاضی",
            "points": "4",
            "value": "96",
            "tolerance": "0.01",
        },
        {
            "type": "short",
            "stem": "واحد اندازه‌گیری جرم در SI چیست؟",
            "topic": "فیزیک",
            "points": "4",
            "accepts": "کیلوگرم|kg",
        },
        {
            "type": "essay",
            "stem": "مفهوم مشتق را در دو خط توضیح دهید.",
            "topic": "ریاضی",
            "points": "10",
            "guide": "به نرخ تغییر لحظه‌ای اشاره شود.",
            "min_words": "20",
        },
        {
            "type": "matching",
            "stem": "هر کشور را به پایتختش وصل کنید.",
            "topic": "جغرافیا",
            "points": "6",
            "pairs": "ایران=>تهران|فرانسه=>پاریس|ژاپن=>توکیو",
        },
        {
            "type": "ordering",
            "stem": "مراحل حل مسئله را به ترتیب درست بچینید.",
            "topic": "ریاضی",
            "points": "6",
            "items": "طرح مسئله|حل|بررسی پاسخ",
        },
        {
            "type": "upload",
            "stem": "تصویر پاسخ خود را بارگذاری کنید.",
            "topic": "عمومی",
            "points": "5",
            "exts": "pdf|jpg|png",
            "max_size": "5",
        },
    ]
    for data in rows:
        writer.writerow([data.get(header, "") for header in HEADERS])
    return "\ufeff" + buffer.getvalue()
