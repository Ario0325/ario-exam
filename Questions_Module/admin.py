from django.contrib import admin

from .models import Question, QuestionTemplate


@admin.register(Question)
class QuestionAdmin(admin.ModelAdmin):
    list_display = ("exam", "type", "stem_short", "points", "position")
    list_filter = ("type", "exam")
    search_fields = ("stem", "topic", "exam__title")
    ordering = ("exam", "position")
    fieldsets = (
        (None, {"fields": ("exam", "client_id", "type", "stem", "topic")}),
        ("نمره‌دهی", {"fields": ("points", "position", "explanation")}),
        ("داده‌ها", {"fields": ("payload", "answer_key")}),
    )

    @admin.display(description="متن سؤال")
    def stem_short(self, obj):
        return obj.stem[:60]


@admin.register(QuestionTemplate)
class QuestionTemplateAdmin(admin.ModelAdmin):
    list_display = ("teacher", "type", "stem_short", "topic", "points", "updated_at")
    list_filter = ("type", "teacher")
    search_fields = ("stem", "topic", "teacher__email", "teacher__full_name")
    ordering = ("-updated_at",)

    @admin.display(description="متن سؤال")
    def stem_short(self, obj):
        return obj.stem[:60]
