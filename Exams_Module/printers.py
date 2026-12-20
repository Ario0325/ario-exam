"""Read-only helpers for the printable exam sheet and its answer key."""

FA_LETTERS = "الفبپتثجچحخدذرزژسشصضطظعغفقکگلمنوهی"


def correct_answer_text(question):
    payload = question.payload or {}
    key = question.answer_key or {}

    if question.type == "single":
        mapping = {option["id"]: option["text"] for option in payload.get("options", [])}
        return mapping.get(key.get("correct_id", ""), "")
    if question.type == "multi":
        mapping = {option["id"]: option["text"] for option in payload.get("options", [])}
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
        return "، ".join(key.get("accepts", [])) or "تصحیح دستی"
    if question.type == "matching":
        left = payload.get("left", [])
        right = {item["id"]: item["text"] for item in payload.get("right", [])}
        return "؛ ".join(
            f"{left[index]['text']} ← {right.get(right_id, '')}"
            for index, right_id in enumerate(key.get("right_ids", []))
            if index < len(left)
        )
    if question.type == "ordering":
        items = {item["id"]: item["text"] for item in payload.get("items", [])}
        return " ← ".join(items.get(item_id, item_id) for item_id in key.get("order", []))
    if question.type == "essay":
        return "پاسخ تشریحی — تصحیح دستی"
    if question.type == "upload":
        return "بارگذاری فایل — تصحیح دستی"
    return ""


def question_print_rows(exam):
    """Everything the print template needs, without exposing any logic there."""
    rows = []
    for index, question in enumerate(exam.questions.order_by("position", "id"), start=1):
        payload = question.payload or {}
        row = {
            "number": index,
            "question": question,
            "type_label": question.get_type_display(),
            "stem": question.stem,
            "points": question.points,
            "options": [],
            "pairs": [],
            "right_bank": [],
            "items": [],
            "blanks": [],
            "labels": payload.get("labels") or ["درست", "نادرست"],
            "unit": payload.get("unit", ""),
            "answer": correct_answer_text(question),
            "explanation": question.explanation,
            "guide": payload.get("guide", ""),
            "exts_text": "، ".join(payload.get("exts", [])),
        }
        if question.type in {"single", "multi"}:
            row["options"] = [
                {"label": FA_LETTERS[i] if i < len(FA_LETTERS) else str(i + 1), "text": option["text"]}
                for i, option in enumerate(payload.get("options", []))
            ]
        elif question.type == "fill":
            blanks = payload.get("blanks", 1)
            row["blanks"] = list(range(1, max(1, int(blanks)) + 1))
        elif question.type == "matching":
            left = payload.get("left", [])
            right = payload.get("right", [])
            # A rotated bank keeps the sheet from giving the pairing away by order.
            rotated = right[1:] + right[:1] if len(right) > 1 else right
            row["pairs"] = [{"left": item["text"]} for item in left]
            row["right_bank"] = [
                {"label": FA_LETTERS[i] if i < len(FA_LETTERS) else str(i + 1), "text": item["text"]}
                for i, item in enumerate(rotated)
            ]
        elif question.type == "ordering":
            items = payload.get("items", [])
            rotated = items[1:] + items[:1] if len(items) > 1 else items
            row["items"] = [item["text"] for item in rotated]
        rows.append(row)
    return rows
