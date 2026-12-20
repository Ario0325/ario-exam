"""Results list, single result, printable report card, certificate and verification."""

from datetime import timedelta

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.paginator import Paginator
from django.shortcuts import redirect
from django.urls import reverse
from django.utils import timezone
from django.views.generic import TemplateView

from Attempts_Module.models import Attempt, Certificate
from Core_Module.mixins import StudentRequiredMixin
from Core_Module.templatetags.ario import fa_digits
from Questions_Module.grading import normalize

from .common import (
    _attempt_for_user,
    _build_review,
    _topic_stats,
    _type_stats,
    normalize_cert_code,
)
from .practice import _practicable

RESULTS_PAGE_SIZE = 10


class ResultsListView(StudentRequiredMixin, TemplateView):
    template_name = "attempts/results.html"

    @staticmethod
    def _quality(score20):
        if score20 >= 18:
            return "عالی", "badge--green", "great"
        if score20 >= 17:
            return "خوب", "badge--brand", "good"
        if score20 >= 10:
            return "قبول", "badge--amber", "low"
        return "نیازمند تمرین", "badge--rose", "low"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        attempts = list(
            Attempt.objects.filter(student=self.request.user)
            .exclude(status=Attempt.Status.IN_PROGRESS)
            .select_related("exam", "exam__teacher")
            .defer("question_order", "option_orders")
            .order_by("-started_at")
        )

        now = timezone.now()
        week_ago = now - timedelta(days=7)
        fortnight_ago = now - timedelta(days=14)
        rows, subject_scores, durations = [], {}, []

        for attempt in attempts:
            percent = attempt.percentage
            score20 = round(percent / 5, 1)
            elapsed = 0
            if attempt.submitted_at and attempt.started_at:
                elapsed = max(
                    0, int((attempt.submitted_at - attempt.started_at).total_seconds())
                )
            if elapsed:
                durations.append(elapsed)
            ended_at = attempt.submitted_at or attempt.started_at
            if ended_at >= week_ago:
                group = "این هفته"
            elif ended_at >= fortnight_ago:
                group = "هفته‌ی گذشته"
            else:
                group = "پیش‌تر"
            quality, badge, bucket = self._quality(score20)
            subject_scores.setdefault(attempt.exam.get_subject_display(), []).append(
                percent
            )
            rows.append(
                {
                    "attempt": attempt,
                    "percent": percent,
                    "score20": score20,
                    "quality": quality,
                    "badge": badge,
                    "bucket": bucket,
                    "group": group,
                    "elapsed": elapsed,
                    "subject": attempt.exam.get_subject_display(),
                    "pending": attempt.needs_review,
                }
            )

        band = (self.request.GET.get("band") or "all").strip()
        if band not in {"all", "great", "good", "low"}:
            band = "all"
        needle = normalize(self.request.GET.get("q") or "")
        visible = [
            row
            for row in rows
            if (band == "all" or row["bucket"] == band)
            and (
                not needle
                or needle
                in normalize(f"{row['attempt'].exam.title} {row['subject']}")
            )
        ]
        page = Paginator(visible, RESULTS_PAGE_SIZE).get_page(
            self.request.GET.get("page") or 1
        )
        groups = [
            {
                "title": title,
                "rows": [row for row in page.object_list if row["group"] == title],
            }
            for title in ("این هفته", "هفته‌ی گذشته", "پیش‌تر")
        ]
        groups = [group for group in groups if group["rows"]]

        averages = {
            subject: round(sum(values) / len(values), 1)
            for subject, values in subject_scores.items()
        }
        best_subject = max(averages, key=averages.get) if averages else ""
        weakest_subject = min(averages, key=averages.get) if averages else ""
        score20s = [row["score20"] for row in rows]
        best_row = max(rows, key=lambda row: row["percent"], default=None)
        passed = len([item for item in attempts if item.passed])
        month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)

        context.update(
            {
                "page_obj": page,
                "results_count": len(visible),
                "results_band": band,
                "results_query": needle,
                "groups": groups,
                "today": timezone.localdate(),
                "chart": {
                    "labels": list(averages.keys()),
                    "values": list(averages.values()),
                    "highlight": (
                        list(averages.keys()).index(best_subject) if best_subject else -1
                    ),
                    "best_subject": best_subject,
                },
                "stats": {
                    "average": round(sum(score20s) / len(score20s), 1) if score20s else 0,
                    "best": best_row["score20"] if best_row else 0,
                    "best_label": best_row["subject"] if best_row else "",
                    "best_date": (
                        best_row["attempt"].submitted_at
                        if best_row and best_row["attempt"].submitted_at
                        else None
                    ),
                    "count": len(score20s),
                    "this_month": len(
                        [
                            item
                            for item in attempts
                            if (item.submitted_at or item.started_at) >= month_start
                        ]
                    ),
                    "passed": passed,
                    "pass_rate": (
                        round(passed / len(score20s) * 100) if score20s else 0
                    ),
                },
                "quick": {
                    "best_subject": best_subject,
                    "best_average": averages.get(best_subject, 0),
                    "best_count": len(subject_scores.get(best_subject, [])),
                    "weak_subject": weakest_subject,
                    "weak_average": averages.get(weakest_subject, 0),
                    "weak_count": len(subject_scores.get(weakest_subject, [])),
                    "avg_duration": (
                        int(sum(durations) / len(durations)) if durations else 0
                    ),
                },
                "meta": {
                    "title": "نتایج من | آریو",
                    "description": "کارنامه‌ها و تاریخچه‌ی آزمون‌های شما در آریو.",
                    "robots": "noindex, nofollow",
                },
            }
        )
        return context


class ResultView(TemplateView):
    template_name = "attempts/result.html"

    def dispatch(self, request, *args, **kwargs):
        self.attempt = _attempt_for_user(request, kwargs["pk"])
        if self.attempt.status == Attempt.Status.IN_PROGRESS:
            messages.info(request, "این آزمون هنوز به پایان نرسیده است.")
            return redirect("attempts:take", slug=self.attempt.exam.slug)
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        attempt = self.attempt
        exam = attempt.exam
        built = _build_review(attempt)
        review = built["review"]
        questions = built["questions"]
        answers = built["answers"]

        elapsed = None
        if attempt.submitted_at:
            elapsed = max(0, int((attempt.submitted_at - attempt.started_at).total_seconds()))
        percentage = round(attempt.percentage)
        show_answers = exam.show_answers or self.request.user.id == exam.teacher_id

        practice_count = 0
        if show_answers and attempt.status in {Attempt.Status.SUBMITTED, Attempt.Status.GRADED}:
            for question in questions:
                if not _practicable(question):
                    continue
                answer = answers.get(question.id)
                if answer is None or not answer.is_correct:
                    practice_count += 1
        passed = attempt.passed
        can_get_certificate = bool(
            passed
            and not attempt.needs_review
            and attempt.status in {Attempt.Status.SUBMITTED, Attempt.Status.GRADED}
        )
        certificate = getattr(attempt, "certificate", None)

        context.update(
            {
                "attempt": attempt,
                "exam": exam,
                "review": review,
                "correct_count": built["correct_count"],
                "wrong_count": built["wrong_count"],
                "unanswered": built["unanswered"],
                "pending_count": built["pending_count"],
                "total_count": len(questions),
                "score_percent": max(0, min(100, percentage)),
                "elapsed": elapsed,
                "type_stats": _type_stats(questions, answers),
                "topic_stats": _topic_stats(questions, answers),
                "show_answers": show_answers,
                "passed": passed,
                "pass_percent": exam.pass_percent,
                "pass_score_20": exam.pass_score_20,
                "score_20": round(attempt.percentage / 5, 1),
                "practice_count": practice_count,
                "can_get_certificate": can_get_certificate,
                "certificate": certificate,
                "report_url": reverse("attempts:report", args=[attempt.pk]),
                "certificate_url": reverse("attempts:certificate", args=[attempt.pk]),
                "is_owner": self.request.user.id == attempt.student_id,
                "meta": {
                    "title": f"کارنامه‌ی {attempt.exam.title} | آریو",
                    "description": "کارنامه و تحلیل پاسخ‌های آزمون.",
                    "robots": "noindex, nofollow",
                },
            }
        )
        return context


class ReportCardView(LoginRequiredMixin, TemplateView):
    """Print-optimised report card for one attempt."""

    template_name = "attempts/report_card.html"

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return super().dispatch(request, *args, **kwargs)
        self.attempt = _attempt_for_user(request, kwargs["pk"])
        if self.attempt.is_in_progress:
            return redirect("attempts:result", pk=self.attempt.pk)
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        attempt = self.attempt
        exam = attempt.exam
        built = _build_review(attempt)
        elapsed = None
        if attempt.submitted_at:
            elapsed = max(
                0, int((attempt.submitted_at - attempt.started_at).total_seconds())
            )
        certificate = getattr(attempt, "certificate", None)
        context.update(
            {
                "attempt": attempt,
                "exam": exam,
                "student": attempt.student,
                "teacher": exam.teacher,
                "review": built["review"],
                "correct_count": built["correct_count"],
                "wrong_count": built["wrong_count"],
                "unanswered": built["unanswered"],
                "pending_count": built["pending_count"],
                "total_count": len(built["questions"]),
                "score_percent": max(0, min(100, round(attempt.percentage))),
                "score_20": round(attempt.percentage / 5, 1),
                "elapsed": elapsed,
                "passed": attempt.passed,
                "pass_percent": exam.pass_percent,
                "pass_score_20": exam.pass_score_20,
                "type_stats": _type_stats(built["questions"], built["answers"]),
                "topic_stats": _topic_stats(built["questions"], built["answers"]),
                "certificate": certificate,
                "verify_url": (
                    self.request.build_absolute_uri(
                        reverse("attempts:verify_code", args=[certificate.code])
                    )
                    if certificate
                    else ""
                ),
                "printed_at": timezone.now(),
                "is_owner": self.request.user.id == attempt.student_id,
                "meta": {
                    "title": f"کارنامه‌ی چاپی {exam.title} | آریو",
                    "description": "نسخه‌ی چاپی کارنامه‌ی آزمون.",
                    "robots": "noindex, nofollow",
                },
            }
        )
        return context


class CertificateView(LoginRequiredMixin, TemplateView):
    """Issue (lazily) and render the verifiable certificate for a passed attempt."""

    template_name = "attempts/certificate.html"

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return super().dispatch(request, *args, **kwargs)
        self.attempt = _attempt_for_user(request, kwargs["pk"])
        attempt = self.attempt
        if attempt.status not in {Attempt.Status.SUBMITTED, Attempt.Status.GRADED}:
            messages.error(request, "برای این تلاش گواهی صادر نمی‌شود.")
            return redirect("attempts:result", pk=attempt.pk)
        if attempt.needs_review:
            messages.info(
                request,
                "تا وقتی معلم پاسخ‌های تشریحی را بازبینی نکند، گواهی صادر نمی‌شود.",
            )
            return redirect("attempts:result", pk=attempt.pk)
        if not attempt.passed:
            messages.error(
                request,
                f"برای دریافت گواهی باید حداقل {fa_digits(attempt.exam.pass_percent)}٪ نمره بگیری.",
            )
            return redirect("attempts:result", pk=attempt.pk)
        self.certificate, _ = Certificate.objects.get_or_create(
            attempt=attempt,
            defaults={"student": attempt.student, "exam": attempt.exam},
        )
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        attempt = self.attempt
        exam = attempt.exam
        context.update(
            {
                "attempt": attempt,
                "exam": exam,
                "student": attempt.student,
                "teacher": exam.teacher,
                "certificate": self.certificate,
                "score_20": round(attempt.percentage / 5, 1),
                "score_percent": max(0, min(100, round(attempt.percentage))),
                "verify_url": self.request.build_absolute_uri(
                    reverse("attempts:verify_code", args=[self.certificate.code])
                ),
                "issued_at": self.certificate.issued_at,
                "meta": {
                    "title": f"گواهی پایان دوره‌ی {exam.title} | آریو",
                    "description": "گواهی پایان دوره با کد استعلام یکتا.",
                    "robots": "noindex, nofollow",
                },
            }
        )
        return context


class VerifyView(TemplateView):
    """Public certificate verification by code (also used as /verify/<code>/)."""

    template_name = "pages/verify.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        raw = self.request.GET.get("code") or kwargs.get("code") or ""
        code = normalize_cert_code(raw)
        certificate = None
        if code:
            certificate = (
                Certificate.objects.select_related(
                    "student", "exam", "exam__teacher", "attempt"
                )
                .filter(code__iexact=code)
                .first()
            )
        # The landing page (/verify/) is a public service page and indexable;
        # lookup results (a code in the URL or query string) are thin and stay
        # out of the index.
        is_lookup = bool(code)
        meta = {
            "title": "استعلام گواهی پایان دوره | آریو",
            "description": (
                "کد استعلام گواهی پایان دوره را وارد کنید تا اصالت گواهی، "
                "نام دارنده و آزمون مربوط به آن بررسی شود."
            ),
            "robots": "noindex, nofollow" if is_lookup else "index, follow",
        }
        if not is_lookup:
            meta["canonical"] = settings.SITE_URL + reverse("attempts:verify")
        context.update(
            {
                "code": code,
                "certificate": certificate,
                "searched": is_lookup,
                "meta": meta,
            }
        )
        return context
