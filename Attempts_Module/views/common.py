"""Shared helpers and type metadata used by several attempt views."""

from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404
from django.urls import reverse

from Attempts_Module.models import Attempt
from Attempts_Module.services import ordered_questions

TYPE_META = {
    "single": ("تک‌گزینه‌ای", "circle-dot"),
    "multi": ("چندگزینه‌ای", "list-checks"),
    "truefalse": ("درست / نادرست", "toggle"),
    "fill": ("جای خالی", "type"),
    "numeric": ("عددی", "hash"),
    "short": ("پاسخ کوتاه", "message"),
    "essay": ("تشریحی", "align-left"),
    "matching": ("تطبیق‌دادن", "link-2"),
    "ordering": ("مرتب‌سازی", "list-ordered"),
    "upload": ("بارگذاری فایل", "upload"),
}


TYPE_TONE = {
    "multi": "qtype--violet",
    "truefalse": "qtype--teal",
    "fill": "qtype--blue",
    "short": "qtype--blue",
    "numeric": "qtype--amber",
    "matching": "qtype--rose",
    "ordering": "qtype--violet",
    "essay": "qtype--violet",
    "upload": "qtype--teal",
}


def _option_map(question):
    return {option["id"]: option["text"] for option in question.payload.get("options", [])}


def _answer_text(question, response):
    if response in (None, {}, []):
        return ""
    payload = question.payload or {}

    if question.type in {"single", "multi"}:
        mapping = _option_map(question)
        ids = response if isinstance(response, list) else [response]
        return "، ".join(mapping.get(str(item), str(item)) for item in ids)

    if question.type == "truefalse":
        labels = payload.get("labels") or ["درست", "نادرست"]
        value = response if isinstance(response, bool) else str(response).lower() in {"true", "1", "درست"}
        return labels[0] if value else labels[1]

    if question.type == "fill":
        values = response if isinstance(response, list) else [response]
        return "، ".join(str(item) for item in values)

    if question.type in {"numeric", "short", "essay"}:
        return str(response)

    if question.type == "matching":
        left = payload.get("left", [])
        right = {item["id"]: item["text"] for item in payload.get("right", [])}
        values = response if isinstance(response, list) else []
        return " ← ".join(
            f"{left[index]['text']}: {right.get(str(value), '')}"
            for index, value in enumerate(values)
            if index < len(left)
        )

    if question.type == "ordering":
        items = {item["id"]: item["text"] for item in payload.get("items", [])}
        values = response if isinstance(response, list) else []
        return " ← ".join(items.get(str(value), str(value)) for value in values)

    if question.type == "upload":
        return response.get("name", "") if isinstance(response, dict) else ""

    return str(response)


def _correct_text(question):
    payload = question.payload or {}
    key = question.answer_key or {}

    if question.type == "single":
        return _option_map(question).get(key.get("correct_id", ""), "")
    if question.type == "multi":
        mapping = _option_map(question)
        return "، ".join(mapping.get(item, item) for item in key.get("correct_ids", []))
    if question.type == "truefalse":
        labels = payload.get("labels") or ["درست", "نادرست"]
        return labels[0] if key.get("value") else labels[1]
    if question.type == "fill":
        return " / ".join("، ".join(options) for options in key.get("accepts", []))
    if question.type == "numeric":
        unit = payload.get("unit", "")
        tolerance = key.get("tolerance", 0)
        text = str(key.get("value", ""))
        if tolerance:
            text += f" ± {tolerance}"
        return f"{text} {unit}".strip()
    if question.type == "short":
        return "، ".join(key.get("accepts", []))
    if question.type == "matching":
        left = payload.get("left", [])
        right = {item["id"]: item["text"] for item in payload.get("right", [])}
        return " ← ".join(
            f"{left[index]['text']}: {right.get(right_id, '')}"
            for index, right_id in enumerate(key.get("right_ids", []))
            if index < len(left)
        )
    if question.type == "ordering":
        items = {item["id"]: item["text"] for item in payload.get("items", [])}
        return " ← ".join(items.get(item_id, item_id) for item_id in key.get("order", []))
    return ""


def _answer_flags(answer):
    """(answered, pending, correct) for one stored answer.

    A written answer that neither grading nor the teacher has touched yet is
    pending, not wrong: reports should say so instead of counting it as a miss.
    """
    if not answer:
        return False, False, False
    answered = answer.response not in (None, {}, []) or bool(answer.file)
    pending = (
        answered and answer.is_correct is None and answer.awarded_points is None
    )
    return answered, pending, bool(answer.is_correct)


def _performance_row(entry):
    """Finish a stats row: pending is excluded from the percentage base."""
    graded = entry["count"] - entry["pending"]
    entry["graded"] = graded
    entry["percent"] = round(entry["correct"] / graded * 100) if graded else 0
    return entry


def _type_stats(questions, answers):
    stats = {}
    for question in questions:
        label, icon = TYPE_META.get(question.type, ("سؤال", "help-circle"))
        entry = stats.setdefault(
            question.type,
            {"label": label, "icon": icon, "count": 0, "correct": 0, "pending": 0},
        )
        entry["count"] += 1
        _, pending, correct = _answer_flags(answers.get(question.id))
        if pending:
            entry["pending"] += 1
        elif correct:
            entry["correct"] += 1
    return [_performance_row(row) for row in stats.values()]


def _topic_stats(questions, answers):
    """Same breakdown per topic, weakest first; blank topics become «عمومی»."""
    stats = {}
    for question in questions:
        topic = (question.topic or "").strip() or "عمومی"
        entry = stats.setdefault(
            topic, {"label": topic, "count": 0, "correct": 0, "pending": 0}
        )
        entry["count"] += 1
        _, pending, correct = _answer_flags(answers.get(question.id))
        if pending:
            entry["pending"] += 1
        elif correct:
            entry["correct"] += 1
    rows = [_performance_row(row) for row in stats.values()]
    rows.sort(key=lambda row: (row["graded"] == 0, row["percent"], -row["count"]))
    return rows


def _question_view(question, attempt, answer, number):
    payload = question.payload or {}
    key = attempt.option_orders or {}
    qid = str(question.id)

    options = payload.get("options", [])
    if question.type in {"single", "multi"} and key.get(qid):
        order = {option_id: index for index, option_id in enumerate(key[qid])}
        options = sorted(options, key=lambda item: order.get(item["id"], 99))

    items = payload.get("items", [])
    if question.type == "ordering" and key.get(f"i{qid}"):
        order = {item_id: index for index, item_id in enumerate(key[f"i{qid}"])}
        items = sorted(items, key=lambda item: order.get(item["id"], 99))

    right = payload.get("right", [])
    if question.type == "matching" and key.get(f"m{qid}"):
        order = {item_id: index for index, item_id in enumerate(key[f"m{qid}"])}
        right = sorted(right, key=lambda item: order.get(item["id"], 99))

    type_label, type_icon = TYPE_META.get(question.type, ("سؤال", "help-circle"))
    response = answer.response if answer else None

    blanks = payload.get("blanks", 1)
    if not isinstance(blanks, int) or blanks < 1:
        blanks = 1
    blank_values = response if isinstance(response, list) else []
    blank_fields = [
        {"number": index + 1, "value": blank_values[index] if index < len(blank_values) else ""}
        for index in range(blanks)
    ]

    match_rows = []
    if question.type == "matching":
        selected = response if isinstance(response, list) else []
        for index, item in enumerate(payload.get("left", [])):
            match_rows.append(
                {"left": item, "selected": selected[index] if index < len(selected) else ""}
            )

    response_text = ""
    if question.type in {"numeric", "short", "essay"} and isinstance(response, str):
        response_text = response

    upload_name = ""
    if question.type == "upload" and isinstance(response, dict):
        upload_name = response.get("name", "")

    return {
        "id": question.id,
        "number": number,
        "type": question.type,
        "type_label": type_label,
        "type_icon": type_icon,
        "type_tone": TYPE_TONE.get(question.type, ""),
        "stem": question.stem,
        "topic": question.topic,
        "points": question.points,
        "options": options,
        "left": payload.get("left", []),
        "right": right,
        "items": items,
        "blanks": blanks,
        "blank_fields": blank_fields,
        "match_rows": match_rows,
        "labels": payload.get("labels") or ["درست", "نادرست"],
        "unit": payload.get("unit", ""),
        "max_length": payload.get("max_length", 300),
        "guide": payload.get("guide", ""),
        "min_words": payload.get("min_words", 0),
        "exts": payload.get("exts", []),
        "exts_text": "، ".join(payload.get("exts", [])),
        "max_size_mb": payload.get("max_size_mb", 10),
        "response": response,
        "response_text": response_text,
        "upload_name": upload_name,
        "flagged": answer.flagged if answer else False,
    }


def _build_review(attempt):
    """Per-question review rows shared by the result page and the print card."""
    answers = {
        answer.question_id: answer
        for answer in attempt.answers.select_related("question")
    }
    questions = ordered_questions(attempt)
    review, correct_count, wrong_count, unanswered, pending = [], 0, 0, 0, 0
    for index, question in enumerate(questions, start=1):
        answer = answers.get(question.id)
        has_response = bool(answer) and (
            answer.response not in (None, {}, []) or answer.file
        )
        if not has_response:
            status, label, css = "unanswered", "بی‌پاسخ", "is-unanswered"
            unanswered += 1
        elif answer.is_correct is None and answer.awarded_points is None:
            status, label, css = "pending", "در انتظار بازبینی", "is-pending"
            pending += 1
        elif answer.is_correct:
            status, label, css = "correct", "پاسخ درست", "is-correct"
            correct_count += 1
        else:
            status, label, css = "wrong", "پاسخ نادرست", "is-wrong"
            wrong_count += 1
        review.append(
            {
                "number": index,
                "question": question,
                "answer": answer,
                "status": status,
                "label": label,
                "css": css,
                "response": answer.response if answer else None,
                "answer_text": _answer_text(question, answer.response) if answer else "",
                "correct_text": _correct_text(question),
                "explanation": question.explanation,
                "awarded": answer.awarded_points if answer else None,
                "file_url": (
                    reverse("attempts:file", args=[attempt.pk, answer.pk])
                    if answer and answer.file
                    else ""
                ),
                "feedback": answer.feedback if answer else "",
                "graded_by": answer.graded_by if answer else "",
                "ai_confidence": answer.ai_confidence if answer else None,
            }
        )
    return {
        "review": review,
        "questions": questions,
        "answers": answers,
        "correct_count": correct_count,
        "wrong_count": wrong_count,
        "unanswered": unanswered,
        "pending_count": pending,
    }


def normalize_cert_code(raw):
    return "".join(ch for ch in str(raw or "").strip().upper() if ch.isalnum())[:20]


def _attempt_for_user(request, pk):
    attempt = get_object_or_404(
        Attempt.objects.select_related("exam", "exam__teacher", "student"), pk=pk
    )
    if attempt.student_id != request.user.id and attempt.exam.teacher_id != request.user.id:
        raise PermissionDenied("به این تلاش دسترسی ندارید.")
    return attempt
