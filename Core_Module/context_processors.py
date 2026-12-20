from django.conf import settings
from django.db.models import Count, Q
from django.utils import timezone

try:
    import jdatetime
except ImportError:  # pragma: no cover
    jdatetime = None


def _badge_counts(request):
    """Sidebar badges for this request, computed at most once."""
    unread = 0
    pending_reviews = 0
    user = request.user
    if user.is_authenticated:
        unread = user.notifications.aggregate(
            unread=Count("pk", filter=Q(is_read=False))
        )["unread"]
        if user.is_teacher:
            from Attempts_Module.models import Attempt

            pending_reviews = Attempt.objects.filter(
                exam__teacher=user, needs_review=True
            ).count()
    return unread, pending_reviews


def ario(request):
    if not hasattr(request, "_ario_badges"):
        request._ario_badges = _badge_counts(request)
    unread, pending_reviews = request._ario_badges

    year = 1404
    if jdatetime is not None:
        year = jdatetime.date.fromgregorian(date=timezone.localdate()).year

    return {
        "site_url": settings.SITE_URL,
        "unread_notifications": unread,
        "teacher_review_count": pending_reviews,
        "current_jalali_year": year,
    }
