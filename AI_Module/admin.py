from django.contrib import admin

from .models import AIUsageLog


@admin.register(AIUsageLog)
class AIUsageLogAdmin(admin.ModelAdmin):
    list_display = (
        "teacher",
        "kind",
        "model",
        "total_tokens",
        "success",
        "latency_ms",
        "created_at",
    )
    list_filter = ("kind", "success", "model")
    search_fields = ("teacher__email", "teacher__full_name", "error_code")
    ordering = ("-created_at",)
    readonly_fields = (
        "teacher",
        "exam",
        "kind",
        "model",
        "prompt_tokens",
        "completion_tokens",
        "total_tokens",
        "cached_tokens",
        "latency_ms",
        "success",
        "error_code",
        "created_at",
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
