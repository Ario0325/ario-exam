from django.conf import settings
from django.db import connection
from django.db.models import Count, Q
from django.http import HttpResponse, JsonResponse
from django.templatetags.static import static
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET
from django.views.generic import TemplateView

from Accounts_Module.models import User
from Attempts_Module.models import Attempt
from Exams_Module.selectors import published_exams, with_exam_stats


class HomeView(TemplateView):
    template_name = "pages/index.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        published = published_exams()
        # One aggregate for both user counters and pre-annotated cards: the
        # template used to run 6 per-card queries plus 4 separate counts.
        user_counts = User.objects.aggregate(
            students=Count("pk", filter=Q(role=User.Role.STUDENT)),
            teachers=Count("pk", filter=Q(role=User.Role.TEACHER)),
        )
        website_url = f"{settings.SITE_URL}/"
        description = (
            "آریو پلتفرم فارسی ساخت و برگزاری آزمون آنلاین رایگان است؛ "
            "۱۰ نوع سؤال، تصحیح خودکار، کارنامه‌ی تحلیلی و مدیریت کلاس — بدون کارت بانکی."
        )
        context.update(
            {
                "featured_exams": with_exam_stats(published.order_by("-published_at"))[:3],
                "stats": {
                    "students": user_counts["students"] or 0,
                    "exams": published.count(),
                    "attempts": Attempt.objects.filter(
                        status__in=[Attempt.Status.SUBMITTED, Attempt.Status.GRADED]
                    ).count(),
                    "teachers": user_counts["teachers"] or 0,
                },
                "meta": {
                    "title": "آریو | ساخت و برگزاری آزمون آنلاین، رایگان و حرفه‌ای",
                    "description": description,
                    "canonical": website_url,
                    "robots": "index, follow",
                },
                "structured_data": {
                    "@context": "https://schema.org",
                    "@graph": [
                        {
                            "@type": "WebSite",
                            "name": "آریو",
                            "alternateName": "Ario Exam",
                            "url": website_url,
                            "description": description,
                            "inLanguage": "fa-IR",
                            "potentialAction": {
                                "@type": "SearchAction",
                                "target": {
                                    "@type": "EntryPoint",
                                    "urlTemplate": (
                                        f"{settings.SITE_URL}{reverse('exams:list')}"
                                        "?q={search_term_string}"
                                    ),
                                },
                                "query-input": "required name=search_term_string",
                            },
                        },
                        {
                            "@type": "Organization",
                            "name": "آریو",
                            "url": website_url,
                            "logo": {
                                "@type": "ImageObject",
                                "url": (
                                    f"{settings.SITE_URL}"
                                    f"{static('img/logo-mark.svg')}"
                                ),
                            },
                        },
                    ],
                },
            }
        )
        return context


def _json_response(payload, status=200):
    response = JsonResponse(payload, status=status)
    response["X-Robots-Tag"] = "noindex, nofollow"
    return response


@require_GET
@never_cache
def healthz(request):
    """Liveness probe: the process is up and serving requests."""
    return _json_response({"ok": True, "status": "alive"})


@require_GET
@never_cache
def readyz(request):
    """Readiness probe: the critical dependency (the database) answers."""
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
    except Exception:
        return _json_response(
            {"ok": False, "status": "unavailable", "database": "down"}, status=503
        )
    return _json_response({"ok": True, "status": "ready", "database": "up"})


def robots_txt(request):
    lines = [
        "User-agent: *",
        "Allow: /",
        "Disallow: /admin/",
        "Disallow: /dashboard/",
        "Disallow: /teacher/",
        "Disallow: /results/",
        "Disallow: /attempts/",
        "Disallow: /practice/",
        "Disallow: /classes/",
        "Disallow: /exams/*/take/",
        "Disallow: /settings/",
        "Disallow: /notifications/",
        "Disallow: /healthz/",
        "Disallow: /readyz/",
        "Disallow: /media/uploads/",
        "",
        f"Sitemap: {settings.SITE_URL}{reverse('sitemap')}",
    ]
    return HttpResponse("\n".join(lines), content_type="text/plain; charset=utf-8")


def web_manifest(request):
    manifest = {
        "name": "آریو — پلتفرم آزمون آنلاین",
        "short_name": "آریو",
        "description": "ساخت و برگزاری آزمون آنلاین رایگان با ۱۰ نوع سؤال، تصحیح خودکار و کارنامه‌ی تحلیلی.",
        "lang": "fa",
        "dir": "rtl",
        "start_url": "/",
        "scope": "/",
        "display": "standalone",
        "orientation": "portrait-primary",
        "background_color": "#F5F7FC",
        "theme_color": "#1F4BFF",
        "icons": [
            {
                # Relative URLs resolve against the manifest URL, so the icons
                # work on localhost and on the production domain alike.
                "src": static("img/favicon.svg"),
                "sizes": "any",
                "type": "image/svg+xml",
                "purpose": "any",
            },
            {
                "src": static("img/logo-mark.svg"),
                "sizes": "any",
                "type": "image/svg+xml",
                "purpose": "maskable",
            },
        ],
    }
    return JsonResponse(manifest, json_dumps_params={"ensure_ascii": False})
