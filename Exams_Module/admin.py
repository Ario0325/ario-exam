from django.contrib import admin

from .models import Bookmark, Exam


@admin.register(Exam)
class ExamAdmin(admin.ModelAdmin):
    list_display = (
        "title",
        "teacher",
        "subject",
        "level",
        "status",
        "duration_minutes",
        "question_count",
        "total_points",
        "created_at",
    )
    list_filter = ("status", "subject", "level", "created_at")
    search_fields = ("title", "description", "teacher__full_name", "teacher__email")
    readonly_fields = ("published_at", "created_at", "updated_at")
    fieldsets = (
        (None, {"fields": ("teacher", "title", "slug", "description")}),
        ("تنظیمات", {
            "fields": (
                "subject",
                "level",
                "duration_minutes",
                "attempts_allowed",
                "status",
                "starts_at",
                "ends_at",
                "published_at",
            )
        }),
        ("گزینه‌ها", {
            "fields": (
                "shuffle_questions",
                "shuffle_options",
                "show_answers",
                "require_all",
            )
        }),
        ("تاریخ‌ها", {"fields": ("created_at", "updated_at")}),
    )

    @admin.display(description="تعداد سؤال")
    def question_count(self, obj):
        return obj.question_count

    @admin.display(description="مجموع امتیاز")
    def total_points(self, obj):
        return obj.total_points


@admin.register(Bookmark)
class BookmarkAdmin(admin.ModelAdmin):
    list_display = ("student", "exam", "created_at")
    search_fields = ("student__full_name", "student__email", "exam__title")
