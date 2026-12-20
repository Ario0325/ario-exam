"""Exam management: results, live monitoring, print, grading, attempts and classes."""

import csv
import math
import re
from datetime import timedelta
from urllib.parse import quote

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.utils import timezone
from django.views import View
from django.views.generic import TemplateView

from Accounts_Module.models import User
from Attempts_Module.models import Answer, Attempt, IntegrityEvent
from Attempts_Module.services import (
    extend_attempt_deadline,
    grant_extra_attempt,
    manual_grade,
)
from Classes_Module.models import Classroom
from Core_Module.mixins import TeacherRequiredMixin
from Core_Module.templatetags.ario import fa_digits
from Exams_Module.models import Exam, ExtraAttemptGrant
from Exams_Module.printers import question_print_rows
from Exams_Module.selectors import with_exam_stats
from Notifications_Module.models import Notification
from Notifications_Module.services import notify
from Questions_Module.grading import normalize

from .ai_grading import ai_review_context
from .manage_stats import answer_aggregates
from .common import (
    RESULTS_PAGE_SIZE,
    REVIEW_PAGE_SIZE,
    _answer_text,
    _as_int,
    _axis_date,
    _jalali_clock,
    _jalali_text,
    _owned_exam,
    _plain_decimal,
    _redirect_back,
)


#: A leading character that spreadsheets read as the start of a formula.
CSV_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def _csv_safe(value):
    """Neutralise CSV formula injection for text cells a student controls.

    Excel/LibreOffice evaluate cells that start with ``=``, ``+``, ``-`` or
    ``@``, so a display name like ``=HYPERLINK(...)`` would become a live
    formula in the teacher's export. A leading apostrophe keeps it as text.
    """
    text = "" if value is None else str(value)
    if text.startswith(CSV_FORMULA_PREFIXES):
        return "'" + text
    return text


class ExamManageView(TeacherRequiredMixin, TemplateView):
    template_name = "exams/manage.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        # Ownership is resolved here, not in dispatch(), so the role gate
        # answers a student with 403 before the exam's existence is revealed.
        exam = get_object_or_404(
            with_exam_stats(Exam.objects.all()),
            slug=self.kwargs["slug"],
            teacher=self.request.user,
        )
        attempts = list(
            Attempt.objects.filter(exam=exam)
            .exclude(status=Attempt.Status.IN_PROGRESS)
            .select_related("student")
            .order_by("-submitted_at")
        )
        active_attempts = list(
            Attempt.objects.filter(exam=exam, status=Attempt.Status.IN_PROGRESS)
            .select_related("student")
            .order_by("deadline_at")
        )
        # Aggregates only need five light columns: streaming them avoids
        # instantiating tens of thousands of Answer/Question/User objects.
        # Full rows are fetched only for the small review / AI panels below.
        answered_by_attempt, stats_by_question = answer_aggregates(exam)
        review_answers = list(
            Answer.objects.filter(attempt__exam=exam, is_correct__isnull=True)
            .exclude(attempt__status=Attempt.Status.IN_PROGRESS)
            .select_related("question", "attempt__student")
            .order_by("-attempt__submitted_at")
        )
        ai_answers = list(
            Answer.objects.filter(attempt__exam=exam, graded_by=Answer.GradedBy.AI)
            .exclude(attempt__status=Attempt.Status.IN_PROGRESS)
            .select_related("question", "attempt__student")
            .order_by("-attempt__submitted_at")
        )
        # Light-weight integrity log, grouped per attempt for the results table.
        integrity_map = {}
        for event in (
            IntegrityEvent.objects.filter(attempt__exam=exam)
            .values("attempt_id", "kind")
            .annotate(total=Count("id"))
        ):
            bucket = integrity_map.setdefault(
                event["attempt_id"],
                {"total": 0, "tab_hidden": 0, "copy": 0, "paste": 0},
            )
            bucket[event["kind"]] = event["total"]
            bucket["total"] += event["total"]
        integrity_total = sum(bucket["total"] for bucket in integrity_map.values())
        integrity_flagged = len(integrity_map)
        extra_map = {
            row["student_id"]: row["extra_attempts"]
            for row in ExtraAttemptGrant.objects.filter(exam=exam).values(
                "student_id", "extra_attempts"
            )
        }
        active_answered = {}
        for attempt_id, response, file_name in Answer.objects.filter(
            attempt_id__in=[item.pk for item in active_attempts]
        ).values_list("attempt_id", "response", "file"):
            if response not in (None, {}, []) or file_name:
                active_answered[attempt_id] = active_answered.get(attempt_id, 0) + 1
        now = timezone.now()
        active_rows = []
        for attempt in active_attempts:
            remaining = max(0, int((attempt.deadline_at - now).total_seconds()))
            active_rows.append(
                {
                    "attempt": attempt,
                    "answered": active_answered.get(attempt.pk, 0),
                    "remaining": remaining,
                    "remaining_text": f"{remaining // 60:02d}:{remaining % 60:02d}",
                    "expired": attempt.deadline_at <= now,
                    "integrity": integrity_map.get(attempt.pk),
                }
            )
        questions = list(exam.questions.all())
        numbers = {
            question.pk: index for index, question in enumerate(questions, start=1)
        }
        rows = []
        for attempt in attempts:
            percent = attempt.percentage
            elapsed = 0
            if attempt.submitted_at and attempt.started_at:
                elapsed = max(
                    0, int((attempt.submitted_at - attempt.started_at).total_seconds())
                )
            rows.append(
                {
                    "attempt": attempt,
                    "percent": percent,
                    "score20": round(percent / 5, 1),
                    "elapsed": elapsed,
                    "elapsed_text": f"{elapsed // 60:02d}:{elapsed % 60:02d}",
                    "pending": attempt.needs_review,
                    "answered": answered_by_attempt.get(attempt.pk, 0),
                    "pill": (
                        "great" if percent >= 85 else "good" if percent >= 70 else "mid"
                    ),
                    "extra": extra_map.get(attempt.student_id, 0),
                    "passed": percent >= exam.pass_percent,
                    "integrity": integrity_map.get(attempt.pk),
                    "integrity_total": integrity_map.get(attempt.pk, {}).get("total", 0),
                }
            )

        question_rows, type_stats = [], {}
        for question in questions:
            stats = stats_by_question.get(
                question.pk, {"answered": 0, "correct": 0, "pending": 0}
            )
            answered, correct, pending = (
                stats["answered"],
                stats["correct"],
                stats["pending"],
            )
            rate = round(correct / answered * 100) if answered else 0
            question_rows.append(
                {
                    "question": question,
                    "answered": answered,
                    "correct": correct,
                    "pending": pending,
                    "rate": rate,
                    "label": (
                        "سخت" if rate < 50 else "متوسط" if rate < 75 else "آسان"
                    ),
                    "badge": (
                        "badge--rose"
                        if rate < 50
                        else "badge--amber"
                        if rate < 75
                        else "badge--green"
                    ),
                    "progress": (
                        "progress--rose"
                        if rate < 50
                        else "progress--amber"
                        if rate < 75
                        else "progress--teal"
                    ),
                }
            )
            bucket = type_stats.setdefault(
                question.get_type_display(),
                {"answered": 0, "correct": 0, "count": 0},
            )
            bucket["answered"] += answered
            bucket["correct"] += correct
            bucket["count"] += 1
        for value in type_stats.values():
            value["rate"] = (
                round(value["correct"] / value["answered"] * 100)
                if value["answered"]
                else 0
            )
            value["label"] = (
                "خوب"
                if value["rate"] >= 75
                else "متوسط"
                if value["rate"] >= 50
                else "نیاز به تمرین"
            )
            value["badge"] = (
                "badge--green"
                if value["rate"] >= 75
                else "badge--amber"
                if value["rate"] >= 50
                else "badge--rose"
            )
            value["progress"] = (
                "progress--teal"
                if value["rate"] >= 75
                else "progress--amber"
                if value["rate"] >= 50
                else "progress--rose"
            )
        type_rows = [
            {"type": key, **value} for key, value in type_stats.items()
        ]
        hardest = sorted(
            [row for row in question_rows if row["answered"]],
            key=lambda row: row["rate"],
        )[:4]

        percentages = [row["percent"] for row in rows]
        sorted_scores = sorted(percentages)
        median = 0
        if sorted_scores:
            middle = len(sorted_scores) // 2
            median = (
                sorted_scores[middle]
                if len(sorted_scores) % 2
                else round(
                    (sorted_scores[middle - 1] + sorted_scores[middle]) / 2, 1
                )
            )
        buckets = [0, 0, 0, 0, 0]
        for percent in percentages:
            buckets[min(4, int(percent // 20))] += 1

        now = timezone.localdate()
        trend = []
        for offset in range(6, -1, -1):
            day = now - timedelta(days=offset)
            trend.append(
                {
                    "date": day,
                    "count": len(
                        [
                            attempt
                            for attempt in attempts
                            if attempt.submitted_at
                            and timezone.localdate(attempt.submitted_at) == day
                        ]
                    ),
                }
            )

        review_rows = []
        for answer in review_answers:
            text = _answer_text(answer)
            review_rows.append(
                {
                    "answer": answer,
                    "number": numbers.get(answer.question_id, "—"),
                    "text": text,
                    "blank": not text,
                }
            )
        review_items = Paginator(review_rows, REVIEW_PAGE_SIZE).get_page(
            self.request.GET.get("rp") or 1
        )

        bucket_labels = ["۰–۲۰", "۲۰–۴۰", "۴۰–۶۰", "۶۰–۸۰", "۸۰–۱۰۰"]
        peak = max(buckets) or 1
        dist_rows = [
            {
                "label": label,
                "count": count,
                "height": max(6, round(count / peak * 100)) if count else 0,
            }
            for label, count in zip(bucket_labels, buckets, strict=False)
        ]
        deadline_progress = 0
        if exam.starts_at and exam.ends_at and exam.ends_at > exam.starts_at:
            elapsed = (timezone.now() - exam.starts_at).total_seconds()
            span = (exam.ends_at - exam.starts_at).total_seconds()
            deadline_progress = max(0, min(100, round(elapsed / span * 100)))

        if exam.is_open:
            status_label, status_class = "در حال اجرا", "status-green"
        elif exam.status == Exam.Status.DRAFT:
            status_label, status_class = "پیش‌نویس", "status-amber"
        else:
            status_label, status_class = "بسته", "status-muted"

        results_query = (self.request.GET.get("student") or "").strip()
        results_state = (self.request.GET.get("state") or "all").strip()
        visible = rows
        if results_state == "pending":
            visible = [row for row in visible if row["pending"]]
        elif results_state == "reviewed":
            visible = [row for row in visible if not row["pending"]]
        if results_query:
            needle = normalize(results_query)
            visible = [
                row
                for row in visible
                if needle
                in normalize(
                    f"{row['attempt'].student.full_name} {row['attempt'].student.email}"
                )
            ]
        results_page = Paginator(visible, RESULTS_PAGE_SIZE).get_page(
            self.request.GET.get("page") or 1
        )
        assigned_classes = list(exam.classrooms.all().order_by("name"))
        assigned_ids = [item.pk for item in assigned_classes]
        available_classes = list(
            Classroom.objects.filter(teacher=self.request.user, is_archived=False)
            .exclude(pk__in=assigned_ids)
            .order_by("name")
        )

        context.update(
            {
                **ai_review_context(exam, ai_answers, numbers, self.request),
                "exam": exam,
                "attempts": attempts,
                "active_attempts": active_rows,
                "active_count": len(active_rows),
                "assigned_classes": assigned_classes,
                "available_classes": available_classes,
                "integrity_total": integrity_total,
                "integrity_flagged": integrity_flagged,
                "pass_score_20": exam.pass_score_20,
                "row_items": results_page,
                "row_total": len(visible),
                "results_query": results_query,
                "results_state": results_state,
                "question_rows": question_rows,
                "hardest": hardest,
                "type_rows": type_rows,
                "review_items": review_items,
                "review_preview": review_rows[:4],
                "review_total": len(review_rows),
                "dist_rows": dist_rows,
                "deadline_progress": deadline_progress,
                "status_label": status_label,
                "status_class": status_class,
                "score_chart": {
                    "values": [row["percent"] for row in reversed(rows[:10])],
                    "labels": [f"پاسخ {index + 1}" for index in range(len(rows[:10]))],
                },
                "trend": {
                    "labels": [_axis_date(item["date"]) for item in trend],
                    "values": [item["count"] for item in trend],
                },
                "distribution": buckets,
                "stats": {
                    "participants": len({row["attempt"].student_id for row in rows}),
                    "responses": len(rows),
                    "average": (
                        round(sum(percentages) / len(percentages), 1)
                        if percentages
                        else 0
                    ),
                    "average20": (
                        round(sum(percentages) / len(percentages) / 5, 1)
                        if percentages
                        else 0
                    ),
                    "median": median,
                    "highest": max(percentages) if percentages else 0,
                    "lowest": min(percentages) if percentages else 0,
                    "pending": len([row for row in rows if row["pending"]]),
                    "pass_rate": (
                        round(
                            len(
                                [
                                    value
                                    for value in percentages
                                    if value >= exam.pass_percent
                                ]
                            )
                            / len(percentages)
                            * 100
                        )
                        if percentages
                        else 0
                    ),
                },
                "meta": {
                    "title": f"مدیریت {exam.title} | آریو",
                    "description": "مدیریت آزمون، سؤال‌ها، نتایج و تحلیل عملکرد.",
                    "robots": "noindex, nofollow",
                },
            }
        )
        return context


class ExamResultsCSVView(TeacherRequiredMixin, View):
    """Spreadsheet export of the report cards — scores only, never answers."""

    def get(self, request, slug):
        exam = _owned_exam(request.user, slug)
        attempts = (
            Attempt.objects.filter(exam=exam)
            .exclude(status=Attempt.Status.IN_PROGRESS)
            .select_related("student")
            .order_by("-submitted_at")
        )
        response = HttpResponse("\ufeff", content_type="text/csv; charset=utf-8")
        desired = f"ario-{exam.slug}-results.csv"
        # Slugs are kept in Persian, so the plain filename stays ASCII and the
        # readable name rides along as RFC 5987 — a raw header value would
        # break the response.
        ascii_name = re.sub(r"[^A-Za-z0-9_.-]", "", desired) or f"ario-{exam.pk}-results.csv"
        response["Content-Disposition"] = (
            f'attachment; filename="{ascii_name}"; '
            f"filename*=UTF-8''{quote(desired)}"
        )
        writer = csv.writer(response)
        writer.writerow(
            ["تلاش", "دانشجو", "ایمیل", "شروع", "ارسال", "نمره", "از", "درصد", "وضعیت"]
        )
        for attempt in attempts:
            writer.writerow(
                [
                    attempt.attempt_no,
                    _csv_safe(attempt.student.full_name or attempt.student.email),
                    _csv_safe(attempt.student.email),
                    _jalali_text(attempt.started_at),
                    _jalali_text(attempt.submitted_at),
                    _plain_decimal(attempt.score),
                    _plain_decimal(attempt.max_score),
                    attempt.percentage,
                    attempt.get_status_display(),
                ]
            )
        return response


class ManualGradeView(TeacherRequiredMixin, View):
    def post(self, request, pk):
        answer = get_object_or_404(
            Answer.objects.select_related("attempt__exam", "question"),
            pk=pk,
            attempt__exam__teacher=request.user,
        )
        try:
            points = float(request.POST.get("points", 0))
        except (TypeError, ValueError):
            points = None
        if points is None or not math.isfinite(points):
            messages.error(request, "امتیاز واردشده معتبر نیست.")
            return redirect("exams:manage", slug=answer.attempt.exam.slug)
        points = max(0.0, min(float(answer.question.points), points))
        try:
            manual_grade(
                answer,
                points,
                request.POST.get("feedback", "").strip(),
            )
        except ValidationError as error:
            messages.error(request, error.messages[0])
        else:
            messages.success(request, "امتیاز ثبت شد.")
        return redirect("exams:manage", slug=answer.attempt.exam.slug)


class ExamLiveView(TeacherRequiredMixin, View):
    """Small JSON feed the manage page polls while an exam is running."""

    def get(self, request, slug):
        exam = _owned_exam(request.user, slug)
        now = timezone.now()
        active = list(
            Attempt.objects.filter(exam=exam, status=Attempt.Status.IN_PROGRESS)
            .select_related("student")
            .order_by("deadline_at")[:50]
        )
        active_ids = [item.pk for item in active]
        answered = {}
        for attempt_id, response, file_name in Answer.objects.filter(
            attempt_id__in=active_ids
        ).values_list("attempt_id", "response", "file"):
            if response not in (None, {}, []) or file_name:
                answered[attempt_id] = answered.get(attempt_id, 0) + 1
        active_integrity = {
            row["attempt_id"]: row["total"]
            for row in IntegrityEvent.objects.filter(attempt_id__in=active_ids)
            .values("attempt_id")
            .annotate(total=Count("id"))
        }
        finished = Attempt.objects.filter(exam=exam).exclude(
            status=Attempt.Status.IN_PROGRESS
        )
        recent = []
        for attempt in (
            finished.select_related("student").order_by("-submitted_at")[:6]
        ):
            recent.append(
                {
                    "name": attempt.student.full_name or attempt.student.email,
                    "percent": attempt.percentage,
                    "score20": round(attempt.percentage / 5, 1),
                    "at": _jalali_clock(attempt.submitted_at or attempt.started_at),
                    "pending": attempt.needs_review,
                }
            )
        totals = finished.aggregate(
            submitted=Count("id"),
            pending_review=Count("id", filter=Q(needs_review=True)),
        )
        total_questions = exam.questions.count()
        return JsonResponse(
            {
                "ok": True,
                "in_progress": len(active),
                "submitted": totals["submitted"] or 0,
                "pending_review": totals["pending_review"] or 0,
                "participants": Attempt.objects.filter(exam=exam)
                .values("student_id")
                .distinct()
                .count(),
                "total_questions": total_questions,
                "integrity_total": IntegrityEvent.objects.filter(attempt__exam=exam).count(),
                "active": [
                    {
                        "name": attempt.student.full_name or attempt.student.email,
                        "answered": answered.get(attempt.pk, 0),
                        "total": total_questions,
                        "remaining": max(0, int((attempt.deadline_at - now).total_seconds())),
                        "integrity": active_integrity.get(attempt.pk, 0),
                    }
                    for attempt in active
                ],
                "recent": recent,
                "updated_at": _jalali_clock(now),
            }
        )


class GrantExtraAttemptView(TeacherRequiredMixin, View):
    """Give one student one more attempt beyond the exam's quota."""

    def post(self, request, slug, student_id):
        exam = _owned_exam(request.user, slug)
        student = get_object_or_404(User, pk=student_id, role=User.Role.STUDENT)
        note = (request.POST.get("note") or "").strip()[:200]
        grant_extra_attempt(exam, student, request.user, note=note)
        messages.success(
            request,
            f"یک فرصت شرکت اضافه برای {student.full_name or student.email} ثبت شد و به او اطلاع داده شد.",
        )
        return _redirect_back(request, f"{reverse('exams:manage', kwargs={'slug': exam.slug})}#panel-results")


class ExtendAttemptView(TeacherRequiredMixin, View):
    """Add minutes to a student's in-progress attempt (the rescue button)."""

    def post(self, request, pk):
        attempt = get_object_or_404(
            Attempt.objects.select_related("exam", "student"),
            pk=pk,
            exam__teacher=request.user,
        )
        minutes = _as_int(request.POST.get("minutes"), 10, 1, 240)
        try:
            extend_attempt_deadline(attempt, minutes)
        except ValidationError as error:
            messages.error(request, error.messages[0])
        else:
            messages.success(
                request,
                f"مهلت تلاش {attempt.student.full_name or attempt.student.email} "
                f"{fa_digits(minutes)} دقیقه تمدید شد و به او اطلاع داده شد.",
            )
        return _redirect_back(
            request, f"{reverse('exams:manage', kwargs={'slug': attempt.exam.slug})}#panel-results"
        )


class ExamPrintView(TeacherRequiredMixin, TemplateView):
    """Clean, printable exam sheet with an optional answer key page."""

    template_name = "exams/print.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        exam = _owned_exam(self.request.user, self.kwargs["slug"])
        include_key = self.request.GET.get("key", "1") != "0"
        context.update(
            {
                "exam": exam,
                "rows": question_print_rows(exam),
                "include_key": include_key,
                "pass_score": exam.pass_score_20,
                "printed_at": timezone.localtime(),
                "meta": {
                    "title": f"برگه‌ی چاپی {exam.title} | آریو",
                    "description": "نسخه‌ی چاپی آزمون و کلید پاسخ.",
                    "robots": "noindex, nofollow",
                },
            }
        )
        return context


class ExamClassAssignView(TeacherRequiredMixin, View):
    """Attach an exam to one of the teacher's classrooms."""

    def post(self, request, slug):
        exam = _owned_exam(request.user, slug)
        classroom = get_object_or_404(
            Classroom, pk=request.POST.get("classroom"), teacher=request.user
        )
        if exam.classrooms.filter(pk=classroom.pk).exists():
            messages.info(request, "این آزمون از قبل به این کلاس اختصاص دارد.")
            return _redirect_back(request, f"{reverse('exams:manage', kwargs={'slug': exam.slug})}#panel-overview")
        exam.classrooms.add(classroom)
        if exam.status == Exam.Status.PUBLISHED and not exam.is_archived:
            url = exam.get_absolute_url()
            for student in User.objects.filter(
                class_memberships__classroom=classroom
            ).distinct():
                notify(
                    student,
                    f"آزمون تازه در کلاس «{classroom.name}»",
                    f"آزمون «{exam.title}» برای کلاس شما در دسترس قرار گرفت.",
                    kind=Notification.Kind.EXAM,
                    url=url,
                )
        messages.success(
            request,
            f"آزمون به کلاس «{classroom.name}» اختصاص یافت؛ فقط اعضای این کلاس می‌توانند آن را ببینند و شرکت کنند.",
        )
        return _redirect_back(request, f"{reverse('exams:manage', kwargs={'slug': exam.slug})}#panel-overview")


class ExamClassRemoveView(TeacherRequiredMixin, View):
    def post(self, request, slug, classroom_id):
        exam = _owned_exam(request.user, slug)
        classroom = get_object_or_404(
            Classroom, pk=classroom_id, teacher=request.user
        )
        exam.classrooms.remove(classroom)
        messages.success(request, f"اختصاص آزمون به کلاس «{classroom.name}» برداشته شد.")
        return _redirect_back(request, f"{reverse('exams:manage', kwargs={'slug': exam.slug})}#panel-overview")
