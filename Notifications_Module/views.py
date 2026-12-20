from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .models import Notification

KIND_UI = {
    Notification.Kind.RESULT: {
        "category": "results",
        "icon": "i-award",
        "tone": "teal",
        "badge": "نتیجه",
        "badge_class": "badge--brand",
        "kind_label": "کارنامه",
        "kind_icon": "i-clipboard",
    },
    Notification.Kind.EXAM: {
        "category": "exams",
        "icon": "i-calendar",
        "tone": "amber",
        "badge": "آزمون",
        "badge_class": "badge--blue",
        "kind_label": "آزمون",
        "kind_icon": "i-calendar",
    },
    Notification.Kind.REMINDER: {
        "category": "exams",
        "icon": "i-clock",
        "tone": "amber",
        "badge": "یادآوری",
        "badge_class": "badge--amber",
        "kind_label": "یادآوری",
        "kind_icon": "i-bell",
    },
    Notification.Kind.SECURITY: {
        "category": "system",
        "icon": "i-shield-check",
        "tone": "",
        "badge": "امنیت",
        "badge_class": "badge--neutral",
        "kind_label": "امنیت",
        "kind_icon": "i-shield-check",
    },
    Notification.Kind.SYSTEM: {
        "category": "system",
        "icon": "i-sparkles",
        "tone": "",
        "badge": "سیستم",
        "badge_class": "badge--neutral",
        "kind_label": "سیستم",
        "kind_icon": "i-info",
    },
}


PAGE_SIZE = 20
CATEGORY_KINDS = {
    "exams": [Notification.Kind.EXAM, Notification.Kind.REMINDER],
    "results": [Notification.Kind.RESULT],
    "system": [Notification.Kind.SECURITY, Notification.Kind.SYSTEM],
}


def _is_ajax(request):
    return request.headers.get("x-requested-with") == "XMLHttpRequest"


def _unread_count(user):
    return user.notifications.filter(is_read=False).count()


@login_required
def notification_list(request):
    today = timezone.localdate()
    queryset = request.user.notifications.all()
    state = (request.GET.get("state") or "all").strip()
    category = (request.GET.get("category") or "all").strip()
    if state == "unread":
        queryset = queryset.filter(is_read=False)
    if category in CATEGORY_KINDS:
        queryset = queryset.filter(kind__in=CATEGORY_KINDS[category])
    page = Paginator(queryset, PAGE_SIZE).get_page(request.GET.get("page") or 1)

    yesterday = today - timedelta(days=1)
    buckets = {"today": [], "yesterday": [], "older": []}
    for item in page.object_list:
        item.ui = KIND_UI.get(item.kind, KIND_UI[Notification.Kind.SYSTEM])
        day = timezone.localdate(item.created_at)
        key = "today" if day == today else "yesterday" if day == yesterday else "older"
        buckets[key].append(item)

    groups = [
        {"key": key, "label": label, "items": buckets[key]}
        for key, label in (("today", "امروز"), ("yesterday", "دیروز"), ("older", "پیش‌تر"))
        if buckets[key]
    ]

    return render(
        request,
        "notifications/list.html",
        {
            "groups": groups,
            "page_obj": page,
            "total": page.paginator.count,
            "unread": _unread_count(request.user),
            "notif_state": state,
            "notif_category": category,
            "filters_active": state != "all" or category != "all",
            "meta": {
                "title": "اعلان‌ها | آریو",
                "description": "اعلان‌های حساب شما در آریو.",
                "robots": "noindex, nofollow",
            },
        },
    )


@login_required
@require_POST
def mark_read(request, pk):
    notification = get_object_or_404(Notification, pk=pk, recipient=request.user)
    notification.is_read = True
    notification.read_at = timezone.now()
    notification.save(update_fields=["is_read", "read_at"])
    if _is_ajax(request):
        return JsonResponse({"ok": True, "unread": _unread_count(request.user)})
    return redirect("notifications:list")


@login_required
@require_POST
def mark_all_read(request):
    request.user.notifications.filter(is_read=False).update(
        is_read=True, read_at=timezone.now()
    )
    if _is_ajax(request):
        return JsonResponse({"ok": True, "unread": 0})
    messages.success(request, "همه‌ی اعلان‌ها خوانده‌شده شدند.")
    return redirect("notifications:list")


@login_required
@require_POST
def dismiss(request, pk):
    notification = get_object_or_404(Notification, pk=pk, recipient=request.user)
    notification.delete()
    if _is_ajax(request):
        return JsonResponse({"ok": True, "unread": _unread_count(request.user)})
    messages.info(request, "اعلان حذف شد.")
    return redirect("notifications:list")
