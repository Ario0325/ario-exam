"""Template helpers for the custom Ario admin theme.

Only presentation concerns live here: dashboard counters, per-model icons and
colour tones, and the current Jalali date used in the dashboard hero.
"""

from django import template
from django.apps import apps
from django.utils import timezone

from Accounts_Module.models import User
from Attempts_Module.models import Attempt
from Classes_Module.models import Classroom
from Exams_Module.models import Exam
from Notifications_Module.models import Notification
from Questions_Module.models import Question

register = template.Library()

MODEL_ICONS = {
    "User": "i-users",
    "LoginAttempt": "i-shield",
    "Exam": "i-clipboard",
    "Bookmark": "i-bookmark",
    "Question": "i-help-circle",
    "QuestionTemplate": "i-layers",
    "Attempt": "i-target",
    "Answer": "i-check-square",
    "Classroom": "i-graduation",
    "Membership": "i-user",
    "Notification": "i-bell",
    "AIUsageLog": "i-sparkles",
    "LogEntry": "i-clock",
}

MODEL_TONES = {
    "User": "blue",
    "LoginAttempt": "rose",
    "Exam": "violet",
    "Bookmark": "amber",
    "Question": "amber",
    "QuestionTemplate": "teal",
    "Attempt": "green",
    "Answer": "green",
    "Classroom": "teal",
    "Membership": "blue",
    "Notification": "rose",
    "AIUsageLog": "violet",
    "LogEntry": "slate",
}

APP_ICONS = {
    "Accounts_Module": "i-users",
    "Exams_Module": "i-clipboard",
    "Questions_Module": "i-help-circle",
    "Attempts_Module": "i-target",
    "Classes_Module": "i-graduation",
    "Notifications_Module": "i-bell",
    "AI_Module": "i-sparkles",
    "Core_Module": "i-settings",
    "auth": "i-shield",
    "contenttypes": "i-layers",
    "sessions": "i-clock",
}

APP_TONES = {
    "Accounts_Module": "blue",
    "Exams_Module": "violet",
    "Questions_Module": "amber",
    "Attempts_Module": "green",
    "Classes_Module": "teal",
    "Notifications_Module": "rose",
    "AI_Module": "violet",
    "Core_Module": "slate",
    "auth": "blue",
    "contenttypes": "slate",
    "sessions": "slate",
}


@register.simple_tag
def admin_model_icon(object_name):
    return MODEL_ICONS.get(object_name, "i-grid")


@register.simple_tag
def admin_model_tone(object_name):
    return MODEL_TONES.get(object_name, "slate")


@register.simple_tag
def admin_app_icon(app_label):
    return APP_ICONS.get(app_label, "i-grid")


@register.simple_tag
def admin_app_tone(app_label):
    return APP_TONES.get(app_label, "slate")


@register.simple_tag
def admin_today():
    return timezone.localdate()


@register.simple_tag(takes_context=True)
def admin_model_count(context, app_label, object_name):
    """Object count for one model, cached per request so the dashboard stays cheap."""
    request = context.get("request")
    cache = {}
    if request is not None:
        cache = getattr(request, "_ario_admin_counts", None)
        if cache is None:
            cache = {}
            request._ario_admin_counts = cache
    key = (app_label, object_name)
    if key not in cache:
        try:
            model = apps.get_model(app_label, object_name)
        except LookupError:
            model = None
        cache[key] = model._default_manager.count() if model is not None else None
    return cache[key]


@register.simple_tag
def admin_overview():
    """Headline numbers for the admin dashboard."""
    today = timezone.localdate()
    attempts = Attempt.objects.all()
    return {
        "students": User.objects.filter(role=User.Role.STUDENT).count(),
        "teachers": User.objects.filter(role=User.Role.TEACHER).count(),
        "staff": User.objects.filter(is_staff=True).count(),
        "exams_published": Exam.objects.filter(status=Exam.Status.PUBLISHED).count(),
        "exams_total": Exam.objects.count(),
        "attempts": attempts.count(),
        "submitted_today": attempts.filter(submitted_at__date=today).count(),
        "pending_review": attempts.filter(needs_review=True).count(),
        "questions": Question.objects.count(),
        "classes": Classroom.objects.count(),
        "notifications": Notification.objects.count(),
    }
