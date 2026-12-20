"""Student badges, computed from finished attempts so they never go stale."""

from collections import OrderedDict
from datetime import timedelta

BADGE_DEFS = OrderedDict(
    [
        (
            "first_exam",
            {
                "title": "اولین قدم",
                "description": "اولین آزمونت را کامل کن.",
                "icon": "i-play-circle",
                "tone": "brand",
                "target": 1,
            },
        ),
        (
            "passer",
            {
                "title": "قبولی",
                "description": "در یک آزمون به نمره‌ی قبولی برس.",
                "icon": "i-check-circle",
                "tone": "teal",
                "target": 1,
            },
        ),
        (
            "perfect",
            {
                "title": "نمره‌ی کامل",
                "description": "یک آزمون را با نمره‌ی ۱۰۰٪ تمام کن.",
                "icon": "i-crown",
                "tone": "amber",
                "target": 1,
            },
        ),
        (
            "high_five",
            {
                "title": "پنج ستاره",
                "description": "در ۵ آزمون نمره‌ی ۸۰٪ یا بالاتر بگیر.",
                "icon": "i-star",
                "tone": "amber",
                "target": 5,
            },
        ),
        (
            "improver",
            {
                "title": "پیشرفت پیوسته",
                "description": "در ۳ آزمون پیاپی نمره‌ات بهتر از آزمون قبل باشد.",
                "icon": "i-trending-up",
                "tone": "teal",
                "target": 3,
            },
        ),
        (
            "busy_week",
            {
                "title": "هفته‌ی پرکار",
                "description": "در ۷ روز، ۵ آزمون کامل کن.",
                "icon": "i-zap",
                "tone": "brand",
                "target": 5,
            },
        ),
        (
            "ten_exams",
            {
                "title": "ده آزمون",
                "description": "۱۰ آزمون را کامل کن.",
                "icon": "i-award",
                "tone": "brand",
                "target": 10,
            },
        ),
        (
            "sharp_shooter",
            {
                "title": "دقت بالا",
                "description": "میانگین ۳ آزمون آخرت ۹۰٪ یا بیشتر باشد.",
                "icon": "i-target",
                "tone": "violet",
                "target": 3,
            },
        ),
    ]
)


def _longest_increasing_streak(percentages):
    best = 0
    run = 0
    previous = None
    for value in percentages:
        if previous is not None and value > previous:
            run += 1
        else:
            run = 1
        best = max(best, run)
        previous = value
    return best


def _busy_week_count(attempts):
    """Largest number of finished attempts inside any 7-day window."""
    stamps = sorted(
        item.submitted_at or item.started_at for item in attempts if (item.submitted_at or item.started_at)
    )
    best = 0
    start = 0
    for end, stamp in enumerate(stamps):
        while stamps[start] < stamp - timedelta(days=7):
            start += 1
        best = max(best, end - start + 1)
    return best


def evaluate_achievements(finished_attempts):
    """Return every badge with earned state, date and progress.

    ``finished_attempts`` is the student's non-in-progress attempts; the list is
    ordered chronologically here so "first", "consecutive" and "recent" mean
    what a student expects.
    """
    ordered = sorted(
        finished_attempts, key=lambda item: item.submitted_at or item.started_at
    )
    percentages = [item.percentage for item in ordered]
    progress = {
        "first_exam": len(ordered),
        "passer": sum(1 for item in ordered if item.passed),
        "perfect": sum(1 for value in percentages if value >= 100),
        "high_five": sum(1 for value in percentages if value >= 80),
        "improver": _longest_increasing_streak(percentages),
        "busy_week": _busy_week_count(ordered),
        "ten_exams": len(ordered),
        "sharp_shooter": (
            len(ordered)
            if len(ordered) >= 3 and sum(percentages[-3:]) / 3 >= 90
            else 0
        ),
    }

    items = []
    for key, meta in BADGE_DEFS.items():
        target = meta["target"]
        current = min(progress.get(key, 0), target)
        earned = current >= target
        earned_at = None
        if earned:
            if key == "first_exam":
                earned_at = ordered[0].submitted_at or ordered[0].started_at
            elif key == "passer":
                earned_at = next(
                    (item.submitted_at or item.started_at for item in ordered if item.passed),
                    None,
                )
            elif key == "perfect":
                earned_at = next(
                    (
                        item.submitted_at or item.started_at
                        for item in ordered
                        if item.percentage >= 100
                    ),
                    None,
                )
            elif key == "high_five":
                hits = [item for item in ordered if item.percentage >= 80]
                earned_at = hits[4].submitted_at or hits[4].started_at
            elif key == "improver":
                earned_at = next(
                    (
                        ordered[index].submitted_at or ordered[index].started_at
                        for index in range(2, len(ordered))
                        if percentages[index] > percentages[index - 1] > percentages[index - 2]
                    ),
                    None,
                )
            elif key in {"ten_exams", "busy_week", "sharp_shooter"}:
                earned_at = ordered[-1].submitted_at or ordered[-1].started_at
        items.append(
            {
                "key": key,
                "title": meta["title"],
                "description": meta["description"],
                "icon": meta["icon"],
                "tone": meta["tone"],
                "target": target,
                "current": current,
                "earned": earned,
                "earned_at": earned_at,
                "progress": round(current / target * 100) if target else 0,
            }
        )
    items.sort(
        key=lambda row: (
            not row["earned"],
            -(row["earned_at"].timestamp() if row["earned_at"] else 0),
            -row["progress"],
        )
    )
    return {
        "items": items,
        "earned": sum(1 for row in items if row["earned"]),
        "total": len(items),
    }
