"""Audit and token accounting for every call to the AI provider."""

from django.conf import settings
from django.db import models


class AIUsageLog(models.Model):
    """One row per provider call: who spent what, on which exam, and whether it worked.

    Rows are the single source of truth for the per-teacher rate limit and the
    daily token budget, and they let the teacher see exactly where tokens go.
    The API key and prompt bodies are deliberately never stored here.
    """

    class Kind(models.TextChoices):
        GENERATE = "generate", "طراحی آزمون"
        GRADE = "grade", "تصحیح پاسخ"

    teacher = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="معلم",
        on_delete=models.CASCADE,
        related_name="ai_usage_logs",
    )
    exam = models.ForeignKey(
        "Exams_Module.Exam",
        verbose_name="آزمون",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="ai_usage_logs",
    )
    kind = models.CharField("نوع کار", max_length=16, choices=Kind.choices)
    model = models.CharField("مدل", max_length=80)
    prompt_tokens = models.PositiveIntegerField("توکن ورودی", default=0)
    completion_tokens = models.PositiveIntegerField("توکن خروجی", default=0)
    total_tokens = models.PositiveIntegerField("مجموع توکن", default=0)
    cached_tokens = models.PositiveIntegerField("توکن کش‌شده", default=0)
    latency_ms = models.PositiveIntegerField("زمان پاسخ (میلی‌ثانیه)", default=0)
    success = models.BooleanField("موفق", default=True)
    error_code = models.CharField("کد خطا", max_length=40, blank=True)
    created_at = models.DateTimeField("زمان", auto_now_add=True)

    class Meta:
        verbose_name = "مصرف هوش مصنوعی"
        verbose_name_plural = "مصرف هوش مصنوعی"
        ordering = ["-created_at"]
        indexes = [
            models.Index(
                fields=["teacher", "created_at"], name="ai_log_teacher_created"
            ),
            models.Index(fields=["kind", "created_at"], name="ai_log_kind_created"),
        ]

    def __str__(self):
        return f"{self.teacher} — {self.get_kind_display()} ({self.total_tokens} توکن)"
