from django.utils import timezone

from Core_Module.templatetags.ario import fa_digits

from .models import Notification


def notify(recipient, title, body="", kind=Notification.Kind.SYSTEM, url=""):
    if recipient is None:
        return None
    if not recipient.accepts_notification(kind):
        return None
    return Notification.objects.create(
        recipient=recipient,
        title=title,
        body=body,
        kind=kind,
        url=url,
    )


def send_deadline_reminders(hours=24, now=None):
    """Remind students about open exams of theirs that close inside ``hours``.

    The site has no scheduler of its own, so this runs from
    ``manage.py notify_reminders`` (cron / Task Scheduler). Re-running inside the
    same window is a no-op: one reminder per student per exam.
    """
    from datetime import timedelta

    from django.contrib.auth import get_user_model

    from Attempts_Module.models import Attempt
    from Exams_Module.models import Bookmark, Exam

    User = get_user_model()

    now = now or timezone.now()
    horizon = now + timedelta(hours=hours)
    exams = Exam.objects.filter(
        status=Exam.Status.PUBLISHED,
        is_archived=False,
        ends_at__isnull=False,
        ends_at__gt=now,
        ends_at__lte=horizon,
    )
    delivered = 0
    for exam in exams:
        url = exam.get_absolute_url()
        interested = set(
            Bookmark.objects.filter(exam=exam).values_list("student_id", flat=True)
        )
        interested.update(
            Attempt.objects.filter(
                exam=exam, status=Attempt.Status.IN_PROGRESS
            ).values_list("student_id", flat=True)
        )
        finished = set(
            Attempt.objects.filter(exam=exam)
            .exclude(status=Attempt.Status.IN_PROGRESS)
            .values_list("student_id", flat=True)
        )
        already = set(
            Notification.objects.filter(
                kind=Notification.Kind.REMINDER,
                url=url,
                created_at__gte=now - timedelta(hours=hours),
            ).values_list("recipient_id", flat=True)
        )
        targets = sorted(interested - finished - already)
        if not targets:
            continue
        minutes_left = max(1, int((exam.ends_at - now).total_seconds() // 60))
        title = f"«{exam.title}» به‌زودی بسته می‌شود"
        body = f"تنها {_human_minutes(minutes_left)} تا پایان مهلت این آزمون باقی است."
        for student in User.objects.filter(pk__in=targets):
            if notify(student, title, body, kind=Notification.Kind.REMINDER, url=url):
                delivered += 1
    return delivered


def _human_minutes(minutes):
    if minutes >= 60:
        hours, rest = divmod(minutes, 60)
        text = f"{hours} ساعت و {rest} دقیقه" if rest else f"{hours} ساعت"
    else:
        text = f"{minutes} دقیقه"
    return fa_digits(text)
