from django.contrib import admin

from .models import Answer, Attempt


class AnswerInline(admin.TabularInline):
    """Read-only overview of the answers so an attempt stays readable at a glance."""

    model = Answer
    extra = 0
    can_delete = False
    show_change_link = True
    fields = ("question", "response", "is_correct", "awarded_points", "flagged", "feedback")
    readonly_fields = fields

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(Attempt)
class AttemptAdmin(admin.ModelAdmin):
    list_display = (
        "student",
        "exam",
        "attempt_no",
        "status",
        "score",
        "max_score",
        "needs_review",
        "started_at",
    )
    list_filter = ("status", "needs_review", "exam")
    search_fields = ("student__full_name", "student__email", "exam__title")
    readonly_fields = ("id", "started_at", "updated_at", "question_order", "option_orders")
    inlines = [AnswerInline]


@admin.register(Answer)
class AnswerAdmin(admin.ModelAdmin):
    list_display = (
        "attempt",
        "question",
        "is_correct",
        "awarded_points",
        "flagged",
        "updated_at",
    )
    list_filter = ("is_correct", "flagged", "attempt__exam")
    search_fields = ("attempt__student__full_name", "question__stem")
