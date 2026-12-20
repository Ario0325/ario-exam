import secrets

from django.conf import settings
from django.db.models import Count, Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.templatetags.static import static
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.text import Truncator
from django.views import View
from django.views.generic import DetailView, ListView

from Accounts_Module import throttle
from Attempts_Module.models import Attempt
from Core_Module.templatetags.ario import fa_digits, jalali

from .access import exam_access, grant_code_access, has_class_access
from .models import Bookmark, Exam
from .selectors import (
    bookmarked_ids,
    catalog_exams,
    published_exams,
    with_exam_stats,
)

PERSIAN_DIGITS_TO_LATIN = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")

OG_IMAGE_PATH = "img/art/og-cover.jpg"
CATALOG_TITLE = "کاتالوگ آزمون‌های آنلاین | آریو"
CATALOG_DESCRIPTION = (
    "آزمون‌های آنلاین رایگان ریاضی، برنامه‌نویسی، آمار، زبان و علوم را ببینید؛ "
    "سطح، مدت و ساختار هر آزمون را مقایسه کنید و همان‌جا شروع کنید."
)


def _absolute_url(path):
    return f"{settings.SITE_URL}{path}"


def _og_image_url():
    return f"{settings.SITE_URL}{static(OG_IMAGE_PATH)}"


def normalize_access_code(value):
    return str(value or "").translate(PERSIAN_DIGITS_TO_LATIN).strip().upper()


def _closed_reason(exam, used_attempts, limit=None):
    """Plain Persian answer for “why can’t I start this exam yet?”."""
    if exam.is_archived:
        return "معلم این آزمون را بایگانی کرده است؛ دیگر برای شرکت باز نیست."
    if exam.status != Exam.Status.PUBLISHED:
        return "این آزمون هنوز پیش‌نویس است و توسط معلم منتشر نشده."
    now = timezone.now()
    if exam.starts_at and now < exam.starts_at:
        return f"این آزمون از {jalali(exam.starts_at, '%Y/%m/%d %H:%M')} باز می‌شود."
    if exam.ends_at and now > exam.ends_at:
        return f"مهلت شرکت در این آزمون در {jalali(exam.ends_at, '%Y/%m/%d %H:%M')} تمام شده است."
    if limit and used_attempts >= limit:
        return (
            f"سهمیه‌ی تو در این آزمون ({fa_digits(limit)} تلاش) کامل شده است."
        )
    return ""


TYPE_ICONS = {
    "single": ("تک‌گزینه‌ای", "i-circle-dot"),
    "multi": ("چندگزینه‌ای", "i-check-square"),
    "truefalse": ("درست / غلط", "i-toggle"),
    "fill": ("جای خالی", "i-pencil-line"),
    "numeric": ("پاسخ عددی", "i-hash"),
    "short": ("پاسخ کوتاه", "i-type"),
    "essay": ("تشریحی", "i-align-left"),
    "matching": ("تطبیق", "i-link"),
    "ordering": ("مرتب‌سازی", "i-list-ordered"),
    "upload": ("بارگذاری فایل", "i-upload"),
}


class ExamListView(ListView):
    template_name = "pages/exams.html"
    paginate_by = 9
    context_object_name = "exams"

    def get_queryset(self):
        return catalog_exams(self.request.GET, self.request.user)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        exams = list(context["exams"])
        params = self.request.GET
        query = (params.get("q") or "").strip()
        subject = (params.get("subject") or "").strip()
        level = (params.get("level") or "").strip()
        sort = (params.get("sort") or "newest").strip()
        saved = params.get("saved") == "1"
        page_obj = context.get("page_obj")
        page_number = page_obj.number if page_obj else 1
        has_facets = bool(subject or level or saved or sort != "newest")
        clean_catalog = _absolute_url(reverse("exams:list"))

        # Indexing rules for catalog states:
        # - internal search and personal "saved" lists: noindex, follow;
        # - subject/level/sort facets: indexable but canonicalised to the clean
        #   catalog so filtered duplicates do not compete with it;
        # - paginated clean catalog: self-canonical with a unique title.
        title = CATALOG_TITLE
        description = CATALOG_DESCRIPTION
        robots = "index, follow"
        canonical = clean_catalog
        if query or saved:
            robots = "noindex, follow"
            canonical = ""
        elif has_facets:
            canonical = clean_catalog
        elif page_number > 1:
            canonical = _absolute_url(f"{reverse('exams:list')}?page={page_number}")
            title = f"کاتالوگ آزمون‌های آنلاین — صفحه‌ی {fa_digits(page_number)} | آریو"
            description = (
                f"صفحه‌ی {fa_digits(page_number)} فهرست آزمون‌های آنلاین رایگان آریو؛ "
                "آزمون‌های ریاضی، برنامه‌نویسی، آمار، زبان و علوم را مقایسه کنید."
            )
        meta = {"title": title, "description": description, "robots": robots}
        if canonical:
            meta["canonical"] = canonical

        structured_data = {
            "@context": "https://schema.org",
            "@type": "CollectionPage",
            "name": "کاتالوگ آزمون‌های آریو",
            "description": CATALOG_DESCRIPTION,
            "url": canonical or clean_catalog,
            "inLanguage": "fa-IR",
            "isPartOf": {
                "@type": "WebSite",
                "name": "آریو",
                "url": _absolute_url("/"),
            },
            "breadcrumb": {
                "@type": "BreadcrumbList",
                "itemListElement": [
                    {
                        "@type": "ListItem",
                        "position": 1,
                        "name": "خانه",
                        "item": _absolute_url("/"),
                    },
                    {
                        "@type": "ListItem",
                        "position": 2,
                        "name": "آزمون‌ها",
                        "item": clean_catalog,
                    },
                ],
            },
            "mainEntity": {
                "@type": "ItemList",
                "numberOfItems": len(exams),
                "itemListElement": [
                    {
                        "@type": "ListItem",
                        "position": offset,
                        "item": {
                            "@type": "LearningResource",
                            "name": exam.title,
                            "url": _absolute_url(exam.get_absolute_url()),
                        },
                    }
                    for offset, exam in enumerate(exams, start=1)
                ],
            },
        }
        context.update(
            {
                "subjects": Exam.Subject.choices,
                "levels": Exam.Level.choices,
                "selected": {
                    "q": params.get("q", ""),
                    "subject": params.get("subject", ""),
                    "level": params.get("level", ""),
                    "sort": params.get("sort", "newest"),
                    "saved": "1" if saved else "",
                },
                "total_count": context["paginator"].count,
                "bookmarked_ids": bookmarked_ids(self.request.user, exams),
                "meta": meta,
                "structured_data": structured_data,
            }
        )
        if self.request.user.is_authenticated:
            context["attempted_exam_ids"] = set(
                Attempt.objects.filter(
                    student=self.request.user, exam__in=exams
                ).values_list("exam_id", flat=True)
            )
        return context


class ExamDetailView(DetailView):
    template_name = "pages/exam_detail.html"
    context_object_name = "exam"

    def get_queryset(self):
        queryset = with_exam_stats(Exam.objects.select_related("teacher"))
        user = self.request.user
        if user.is_authenticated and user.is_teacher:
            return queryset.filter(
                Q(teacher=user)
                | Q(
                    status=Exam.Status.PUBLISHED,
                    is_private=False,
                    classrooms__isnull=True,
                )
            ).distinct()
        return queryset.filter(status=Exam.Status.PUBLISHED)

    def _gate_response(self, reason, error=""):
        exam = self.object
        status = 200 if reason == "code" else 403
        return render(
            self.request,
            "pages/exam_gate.html",
            {
                "exam": exam,
                "reason": reason,
                "error": error,
                "next": self.request.get_full_path(),
                "meta": {
                    "title": f"ورود به آزمون {exam.title} | آریو",
                    "description": "این آزمون با کد ورود یا عضویت در کلاس در دسترس است.",
                    "robots": "noindex, nofollow",
                },
            },
            status=status,
        )

    def get(self, request, *args, **kwargs):
        self.object = self.get_object()
        allowed, reason = exam_access(request, self.object)
        if not allowed:
            return self._gate_response(reason)
        return super().get(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        exam = self.object
        user_attempts = Attempt.objects.none()
        limit = exam.attempts_allowed or None
        if self.request.user.is_authenticated:
            user_attempts = exam.attempts.filter(student=self.request.user)
            if self.request.user.is_student:
                limit = exam.attempts_limit_for(self.request.user)
        used = user_attempts.count()
        active_attempt = None
        if exam.is_open:
            active_attempt = user_attempts.filter(
                status=Attempt.Status.IN_PROGRESS, deadline_at__gte=timezone.now()
            ).first()
        can_start = exam.is_open and (
            active_attempt is not None or not limit or used < limit
        )
        context["active_attempt"] = active_attempt
        total_questions = exam.question_count or 1
        breakdown = []
        for row in (
            exam.questions.values("type")
            .annotate(total=Count("pk"))
            .order_by("-total")
        ):
            label, icon = TYPE_ICONS.get(row["type"], (row["type"], "i-help"))
            breakdown.append(
                {
                    "label": label,
                    "icon": icon,
                    "count": row["total"],
                    "percent": round(row["total"] / total_questions * 100),
                }
            )
        restricted = exam.is_private or exam.is_class_only
        canonical_url = _absolute_url(exam.get_absolute_url())
        website_url = _absolute_url("/")
        logo_url = f"{settings.SITE_URL}{static('img/logo-mark.svg')}"
        meta = {
            "title": f"{exam.title} | آریو",
            "description": Truncator(exam.description or exam.title).chars(160),
            "canonical": canonical_url,
            "robots": (
                "noindex, nofollow"
                if restricted or exam.status != Exam.Status.PUBLISHED
                else ("noindex, follow" if exam.is_archived else "index, follow")
            ),
        }
        resource = {
            "@type": "LearningResource",
            "name": exam.title,
            "description": (exam.description or exam.title)[:300],
            "url": canonical_url,
            "image": _og_image_url(),
            "inLanguage": "fa-IR",
            "isAccessibleForFree": True,
            "educationalLevel": exam.get_level_display(),
            "learningResourceType": "آزمون آنلاین",
            "timeRequired": f"PT{exam.duration_minutes}M",
            "author": {
                "@type": "Person",
                "name": exam.teacher.full_name or "معلم آریو",
            },
            "provider": {
                "@type": "Organization",
                "name": "آریو",
                "url": website_url,
                "logo": {"@type": "ImageObject", "url": logo_url},
            },
            "isPartOf": {"@type": "WebSite", "name": "آریو", "url": website_url},
        }
        if exam.published_at:
            resource["datePublished"] = exam.published_at.isoformat()
        if getattr(exam, "updated_at", None):
            resource["dateModified"] = exam.updated_at.isoformat()
        breadcrumbs = {
            "@type": "BreadcrumbList",
            "itemListElement": [
                {
                    "@type": "ListItem",
                    "position": 1,
                    "name": "خانه",
                    "item": website_url,
                },
                {
                    "@type": "ListItem",
                    "position": 2,
                    "name": "آزمون‌ها",
                    "item": _absolute_url(reverse("exams:list")),
                },
                {
                    "@type": "ListItem",
                    "position": 3,
                    "name": exam.title,
                    "item": canonical_url,
                },
            ],
        }
        structured_data = {
            "@context": "https://schema.org",
            "@graph": [resource, breadcrumbs],
        }
        context.update(
            {
                "type_breakdown": breakdown,
                "teacher_exam_count": exam.teacher.exams.filter(
                    status=Exam.Status.PUBLISHED, is_archived=False
                ).count(),
                "share_url": self.request.build_absolute_uri(exam.get_absolute_url()),
                "can_start": can_start,
                "closed_reason": "" if can_start else _closed_reason(exam, used, limit),
                "used_attempts": used,
                "attempts_limit": limit,
                "extra_attempts": (
                    max(0, limit - exam.attempts_allowed)
                    if limit and self.request.user.is_authenticated
                    else 0
                ),
                "remaining_attempts": (
                    None if not limit else max(0, limit - used)
                ),
                "is_bookmarked": self.request.user.is_authenticated
                and Bookmark.objects.filter(
                    student=self.request.user, exam=exam
                ).exists(),
                "similar": with_exam_stats(
                    published_exams().filter(subject=exam.subject).exclude(pk=exam.pk)
                )[:3],
                "question_types": sorted(
                    {question.get_type_display() for question in exam.questions.all()}
                ),
                "meta": meta,
                "structured_data": structured_data,
            }
        )
        return context


class ExamGateView(View):
    """Unlock a private exam with its access code (kept in the session)."""

    def get(self, request, slug):
        return redirect("exams:detail", slug=slug)

    def post(self, request, slug):
        exam = get_object_or_404(Exam, slug=slug, status=Exam.Status.PUBLISHED)
        if exam.is_class_only and not has_class_access(request.user, exam):
            return render(
                request,
                "pages/exam_gate.html",
                {
                    "exam": exam,
                    "reason": "class",
                    "error": "",
                    "next": exam.get_absolute_url(),
                    "meta": {
                        "title": f"ورود به آزمون {exam.title} | آریو",
                        "description": "این آزمون مخصوص اعضای کلاس است.",
                        "robots": "noindex, nofollow",
                    },
                },
                status=403,
            )
        # The code is short by design, so guessing has to be rate-limited:
        # five wrong tries per IP per exam in a ten-minute window.
        ip = throttle.client_ip(request)
        throttle_email = f"gate:{exam.pk}"
        throttle_key = throttle.key_for(throttle_email, ip)
        if throttle.is_blocked(throttle_key):
            return render(
                request,
                "pages/exam_gate.html",
                {
                    "exam": exam,
                    "reason": "code",
                    "error": "تلاش‌های ناموفق زیاد بوده است؛ چند دقیقه‌ی دیگر دوباره امتحان کن.",
                    "next": request.POST.get("next") or "",
                    "meta": {
                        "title": f"ورود به آزمون {exam.title} | آریو",
                        "description": "این آزمون با کد ورود در دسترس است.",
                        "robots": "noindex, nofollow",
                    },
                },
                status=429,
            )
        entered = normalize_access_code(request.POST.get("code"))
        if exam.access_code and secrets.compare_digest(entered, exam.access_code.upper()):
            throttle.reset(throttle_email, ip)
            grant_code_access(request, exam)
            target = request.POST.get("next") or exam.get_absolute_url()
            if not url_has_allowed_host_and_scheme(
                target, allowed_hosts={request.get_host()}, require_https=request.is_secure()
            ):
                target = exam.get_absolute_url()
            return redirect(target)
        throttle.record(throttle_email, ip)
        return render(
            request,
            "pages/exam_gate.html",
            {
                "exam": exam,
                "reason": "code",
                "error": "کد ورود درست نیست؛ کد را از معلم بگیر و دوباره وارد کن.",
                "next": request.POST.get("next") or "",
                "entered_code": entered,
                "meta": {
                    "title": f"ورود به آزمون {exam.title} | آریو",
                    "description": "این آزمون با کد ورود در دسترس است.",
                    "robots": "noindex, nofollow",
                },
            },
        )


class BookmarkToggleView(View):
    def post(self, request, slug):
        if not request.user.is_authenticated:
            return JsonResponse({"ok": False, "login_required": True}, status=401)
        exam = get_object_or_404(Exam, slug=slug, status=Exam.Status.PUBLISHED)
        bookmark, created = Bookmark.objects.get_or_create(
            student=request.user, exam=exam
        )
        if not created:
            bookmark.delete()
        return JsonResponse({"ok": True, "bookmarked": created})
