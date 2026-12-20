from datetime import timedelta

from django.core.paginator import Paginator
from django.db.models import (
    Avg,
    Case,
    Count,
    ExpressionWrapper,
    F,
    FloatField,
    IntegerField,
    OuterRef,
    Q,
    Subquery,
    Sum,
    Value,
    When,
)
from django.db.models.functions import Coalesce
from django.utils import timezone

from Attempts_Module.achievements import evaluate_achievements
from Attempts_Module.models import Attempt
from Questions_Module.models import Question

from .models import Bookmark, Exam

EXAMS_PAGE_SIZE = 6
GRADED_STATUSES = (Attempt.Status.SUBMITTED, Attempt.Status.GRADED)


def with_exam_stats(queryset):
    """Attach question/point/participant totals as correlated subqueries.

    Exam cards read these three properties for every row; without the
    annotation that is three extra queries per card.
    """
    question_stats = (
        Question.objects.filter(exam=OuterRef("pk"))
        .values("exam")
        .annotate(total=Count("pk"), points=Sum("points"))
    )
    participants = (
        Attempt.objects.filter(exam=OuterRef("pk"), status__in=GRADED_STATUSES)
        .values("exam")
        .annotate(total=Count("student_id", distinct=True))
        .values("total")
    )
    classrooms = (
        Exam.classrooms.through.objects.filter(exam_id=OuterRef("pk"))
        .values("exam_id")
        .annotate(total=Count("classroom_id"))
        .values("total")
    )
    return queryset.annotate(
        stat_questions=Coalesce(
            Subquery(question_stats.values("total"), output_field=IntegerField()), 0
        ),
        stat_points=Coalesce(
            Subquery(question_stats.values("points"), output_field=IntegerField()), 0
        ),
        stat_participants=Coalesce(
            Subquery(participants, output_field=IntegerField()), 0
        ),
        stat_classrooms=Coalesce(
            Subquery(classrooms, output_field=IntegerField()), 0
        ),
    )


def published_exams():
    """Public catalog: neither private nor tied to a classroom."""
    return (
        Exam.objects.filter(
            status=Exam.Status.PUBLISHED,
            is_archived=False,
            is_private=False,
            classrooms__isnull=True,
        )
        .select_related("teacher")
    )


def catalog_exams(params, user=None):
    queryset = published_exams()
    query = (params.get("q") or "").strip()
    subject = (params.get("subject") or "").strip()
    level = (params.get("level") or "").strip()
    sort = (params.get("sort") or "newest").strip()

    if params.get("saved") == "1":
        if user is not None and user.is_authenticated:
            queryset = queryset.filter(bookmarks__student=user).distinct()
        else:
            queryset = queryset.none()
    if query:
        queryset = queryset.filter(
            Q(title__icontains=query)
            | Q(description__icontains=query)
            | Q(teacher__full_name__icontains=query)
        )
    if subject in Exam.Subject.values:
        queryset = queryset.filter(subject=subject)
    if level in Exam.Level.values:
        queryset = queryset.filter(level=level)

    if sort == "popular":
        # Count attempts with a correlated subquery instead of a GROUP BY join.
        # A plain Count("attempts") multiplied rows with the question/attempt
        # stats subqueries and made the paginated COUNT(*) take seconds once an
        # exam had thousands of attempts.
        attempt_counts = (
            Attempt.objects.filter(exam=OuterRef("pk"))
            .values("exam")
            .annotate(total=Count("pk"))
            .values("total")
        )
        queryset = queryset.annotate(
            participants=Coalesce(
                Subquery(attempt_counts, output_field=IntegerField()), 0
            )
        ).order_by("-participants", "-published_at")
    elif sort == "oldest":
        queryset = queryset.order_by("published_at")
    else:
        queryset = queryset.order_by("-published_at", "-created_at")
    return with_exam_stats(queryset)


def bookmarked_ids(user, exams):
    if not user.is_authenticated:
        return set()
    return set(
        Bookmark.objects.filter(student=user, exam__in=exams).values_list(
            "exam_id", flat=True
        )
    )


def _attempt_seconds(attempt):
    if attempt.started_at and attempt.submitted_at:
        return max(0, int((attempt.submitted_at - attempt.started_at).total_seconds()))
    return 0


def _score_pill(percent):
    if percent >= 85:
        return "great"
    if percent >= 70:
        return "good"
    return "mid"


def _weekly_goal(finished, now):
    """Weekly target built from the student's own pace instead of a constant.

    One exam more than the average week, clamped to 2..8 so a dormant account
    is not asked for eight tests and a fresh one still gets a reachable number.
    """
    stamps = [item.submitted_at or item.started_at for item in finished]
    stamps = [stamp for stamp in stamps if stamp]
    if not stamps:
        return 3
    weeks_active = max(1, ((now - min(stamps)).days + 6) // 7)
    pace = (len(stamps) + weeks_active - 1) // weeks_active
    return max(2, min(8, pace + 1))


def student_dashboard_context(student):
    now = timezone.now()
    attempts = (
        Attempt.objects.filter(student=student)
        .select_related("exam", "exam__teacher")
        .order_by("-started_at")
    )
    finished = list(attempts.exclude(status=Attempt.Status.IN_PROGRESS))
    finished.sort(key=lambda item: item.submitted_at or item.started_at)

    percentages = [item.percentage for item in finished]
    average = round(sum(percentages) / len(percentages), 1) if percentages else 0
    week_start = now - timedelta(days=7)
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    this_week = [
        item for item in finished if (item.submitted_at or item.started_at) >= week_start
    ]
    this_month = [
        item for item in finished if (item.submitted_at or item.started_at) >= month_start
    ]
    practice_seconds = sum(_attempt_seconds(item) for item in this_week)

    recent = []
    for attempt in reversed(finished[-4:]):
        percent = attempt.percentage
        recent.append(
            {
                "attempt": attempt,
                "percent": percent,
                "pill": _score_pill(percent),
                "elapsed": _attempt_seconds(attempt),
            }
        )

    def series(days=None):
        pool = finished
        if days:
            boundary = now - timedelta(days=days)
            pool = [
                item
                for item in finished
                if (item.submitted_at or item.started_at) >= boundary
            ]
        pool = pool[-8:]
        digits = "۰۱۲۳۴۵۶۷۸۹"
        return {
            "labels": [
                f"آزمون {''.join(digits[int(char)] for char in str(index + 1))}"
                for index in range(len(pool))
            ],
            "values": [item.percentage for item in pool],
        }

    upcoming = list(
        with_exam_stats(published_exams())
        .filter(Q(ends_at__isnull=True) | Q(ends_at__gte=now))
        .order_by("starts_at", "published_at")[:3]
    )
    next_exam = upcoming[0] if upcoming else None
    countdown_minutes = 0
    if next_exam and next_exam.starts_at and next_exam.starts_at > now:
        countdown_minutes = int((next_exam.starts_at - now).total_seconds() // 60)

    attempted_ids = {item.exam_id for item in finished}
    recommendations = [
        exam
        for exam in with_exam_stats(published_exams()).order_by("-published_at")[:8]
        if exam.pk not in attempted_ids
    ][:3]

    goal_target = _weekly_goal(finished, now)
    goal_done = min(len(this_week), goal_target)
    active_attempt = next(
        (
            item
            for item in attempts[:8]
            if item.status == Attempt.Status.IN_PROGRESS
            and item.deadline_at >= now
        ),
        None,
    )

    # Classrooms this student belongs to, with the exams assigned to them.
    from Classes_Module.models import Membership

    memberships = list(
        Membership.objects.filter(student=student)
        .select_related("classroom")
        .order_by("-joined_at")
    )
    classroom_ids = [item.classroom_id for item in memberships if not item.classroom.is_archived]
    class_exams = []
    if classroom_ids:
        class_exams = list(
            with_exam_stats(
                Exam.objects.filter(
                    classrooms__id__in=classroom_ids,
                    status=Exam.Status.PUBLISHED,
                    is_archived=False,
                    is_private=False,
                )
                .select_related("teacher")
                .distinct()
                .order_by("starts_at", "published_at")
            )
        )
    my_classes = []
    for membership in memberships:
        classroom = membership.classroom
        my_classes.append(
            {
                "classroom": classroom,
                "exams": [exam for exam in class_exams if classroom in exam.classrooms.all()],
            }
        )

    return {
        "attempts": attempts[:8],
        "active_attempt": active_attempt,
        "finished_attempts": finished,
        "recent_results": recent,
        "upcoming_exams": upcoming,
        "class_exams": class_exams,
        "my_classes": my_classes,
        "next_exam": next_exam,
        "countdown_minutes": countdown_minutes,
        "recommendations": recommendations,
        "achievements": evaluate_achievements(finished),
        "chart": {
            "week": series(7),
            "month": series(30),
            "term": series(None),
        },
        "goal": {
            "target": goal_target,
            "done": goal_done,
            "remaining": max(0, goal_target - goal_done),
            "percent": round(goal_done / goal_target * 100),
        },
        "stats": {
            "attempts": attempts.count(),
            "average": average,
            "average20": round(average / 5, 1),
            "passed": len([item for item in finished if item.passed]),
            "best": max(percentages) if percentages else 0,
            "this_month": len(this_month),
            "this_week": len(this_week),
            "practice_hours": round(practice_seconds / 3600, 1),
        },
    }


def teacher_dashboard_context(teacher, page_number=None, view="active"):
    now = timezone.now()
    week_ago = now - timedelta(days=7)
    own = with_exam_stats(Exam.objects.filter(teacher=teacher))
    exams = list(own.filter(is_archived=False).order_by("-created_at"))
    archived_view = view == "archived"
    listed = (
        own.filter(is_archived=True).order_by("-archived_at", "-created_at")
        if archived_view
        else exams
    )
    exam_page = Paginator(list(listed), EXAMS_PAGE_SIZE).get_page(page_number)
    attempts = Attempt.objects.filter(exam__teacher=teacher)
    finished = attempts.exclude(status=Attempt.Status.IN_PROGRESS)
    percentage_expr = Case(
        When(max_score=0, then=Value(0.0)),
        default=ExpressionWrapper(
            F("score") * 100.0 / F("max_score"), output_field=FloatField()
        ),
        output_field=FloatField(),
    )
    totals = finished.aggregate(
        done=Count("id"),
        average=Avg(percentage_expr),
        students=Count("student_id", distinct=True),
    )
    finished_count = totals["done"] or 0
    average = round(totals["average"] or 0, 1)
    started = attempts.count()
    completion = round(finished_count / started * 100) if started else 0
    by_exam = {
        row["exam_id"]: {
            "students": row["students"],
            "count": row["count"],
            "average": row["average"] or 0,
        }
        for row in finished.values("exam_id").annotate(
            students=Count("student_id", distinct=True),
            count=Count("id"),
            average=Avg(percentage_expr),
        )
    }

    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    this_month = finished.filter(
        Q(submitted_at__gte=month_start)
        | Q(submitted_at__isnull=True, started_at__gte=month_start)
    ).count()
    fresh = finished.filter(
        Q(submitted_at__gte=week_ago)
        | Q(submitted_at__isnull=True, started_at__gte=week_ago)
    ).count()

    rows, chart_labels, chart_values = [], [], []
    for exam in exam_page.object_list:
        bucket = by_exam.get(exam.pk) or {"students": 0, "count": 0, "average": 0}
        exam_average = round(bucket["average"], 1) if bucket["count"] else 0
        if exam.is_archived:
            status_label, status_class = "بایگانی‌شده", "status-muted"
        elif exam.is_open:
            status_label, status_class = "فعال", "status-green"
        elif exam.status == Exam.Status.DRAFT:
            status_label, status_class = "پیش‌نویس", "status-amber"
        else:
            status_label, status_class = "بسته", "status-muted"
        rows.append(
            {
                "exam": exam,
                "participants": bucket["students"],
                "average": exam_average,
                "status_label": status_label,
                "status_class": status_class,
            }
        )
        if bucket["count"]:
            chart_labels.append(exam.title.replace(",", " ")[:18])
            chart_values.append(exam_average)

    open_exams = [exam for exam in exams if exam.is_open]
    live_exam = open_exams[0] if open_exams else (exams[0] if exams else None)
    live_bucket = by_exam.get(live_exam.pk) if live_exam else None
    live_responses = live_bucket["count"] if live_bucket else 0
    live_participants = live_bucket["students"] if live_bucket else 0
    live_pending = (
        attempts.filter(exam=live_exam, needs_review=True).count() if live_exam else 0
    )
    days_left = 0
    if live_exam and live_exam.ends_at and live_exam.ends_at > now:
        days_left = max(1, (live_exam.ends_at - now).days + 1)

    review_query = attempts.filter(needs_review=True)
    needs_review = list(
        review_query.select_related("exam", "student")
        .defer("question_order", "option_orders")
        .order_by("-submitted_at")[:4]
    )
    highlight = (
        chart_values.index(min(chart_values)) if chart_values else -1
    )
    weakest = chart_labels[highlight] if highlight >= 0 else ""

    return {
        "exam_rows": rows,
        "page_obj": exam_page,
        "archived_view": archived_view,
        "archived_count": own.filter(is_archived=True).count(),
        "active_count": len(exams),
        "live_exam": live_exam,
        "live": {
            "responses": live_responses,
            "pending": live_pending,
            "days_left": days_left,
            "participants": live_participants,
        },
        "chart": {
            "labels": chart_labels,
            "values": chart_values,
            "highlight": highlight,
            "weakest": weakest,
        },
        "stats": {
            "exams": len(exams),
            "active": len(open_exams),
            "published": len(
                [exam for exam in exams if exam.status == Exam.Status.PUBLISHED]
            ),
            "students": attempts.values("student_id").distinct().count(),
            "completed": finished_count,
            "average": average,
            "average20": round(average / 5, 1),
            "completion": completion,
            "this_month": this_month,
            "fresh": fresh,
        },
        "needs_review": needs_review,
        "needs_review_count": review_query.count(),
        "recent_attempts": list(
            finished.select_related("exam", "student")
            .defer("question_order", "option_orders")
            .order_by("-submitted_at", "-started_at")[:8]
        ),
    }
