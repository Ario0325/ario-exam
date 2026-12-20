import uuid

from django.conf import settings
from django.db import models

from Core_Module.models import TimeStampedModel


def new_client_id():
    return uuid.uuid4().hex


class Question(TimeStampedModel):
    class Type(models.TextChoices):
        SINGLE = "single", "تک‌گزینه‌ای"
        MULTI = "multi", "چندگزینه‌ای"
        TRUE_FALSE = "truefalse", "درست / نادرست"
        FILL = "fill", "جای خالی"
        NUMERIC = "numeric", "عددى"
        SHORT = "short", "پاسخ کوتاه"
        ESSAY = "essay", "تشریحی"
        MATCHING = "matching", "تطبیق‌دادن"
        ORDERING = "ordering", "مرتب‌سازی"
        UPLOAD = "upload", "بارگذاری فایل"

    exam = models.ForeignKey(
        "Exams_Module.Exam",
        verbose_name="آزمون",
        on_delete=models.CASCADE,
        related_name="questions",
    )
    client_id = models.CharField(
        "شناسه‌ی سؤال در سازنده", max_length=64, default=new_client_id
    )
    type = models.CharField("نوع سؤال", max_length=20, choices=Type.choices)
    stem = models.TextField("متن سؤال")
    topic = models.CharField("مبحث", max_length=120, blank=True)
    points = models.PositiveSmallIntegerField("امتیاز", default=5)
    position = models.PositiveIntegerField("ترتیب", default=0)
    payload = models.JSONField("داده‌های نمایشی", default=dict)
    answer_key = models.JSONField("کلید پاسخ", default=dict, blank=True)
    explanation = models.TextField("پاسخ تشریحی", blank=True)

    class Meta:
        verbose_name = "سؤال"
        verbose_name_plural = "سؤال‌ها"
        ordering = ["position", "id"]
        indexes = [
            models.Index(fields=["exam", "position"], name="question_exam_position"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["exam", "client_id"], name="unique_question_client_id"
            )
        ]

    def __str__(self):
        return f"{self.get_type_display()} — {self.stem[:50]}"

    def clean(self):
        from .payloads import validate_question

        if self.exam_id:
            validate_question(self.type, self.payload, self.answer_key)

    def student_payload(self):
        return self.payload


class QuestionTemplate(TimeStampedModel):
    """A reusable question owned by a teacher, independent of any exam.

    Importing a template copies its content into the exam; editing or deleting
    the template later must never touch an exam or report card built from it.
    """

    teacher = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="معلم",
        on_delete=models.CASCADE,
        related_name="question_templates",
    )
    type = models.CharField("نوع سؤال", max_length=20, choices=Question.Type.choices)
    stem = models.TextField("متن سؤال")
    topic = models.CharField("مبحث", max_length=120, blank=True)
    points = models.PositiveSmallIntegerField("امتیاز", default=5)
    payload = models.JSONField("داده‌های نمایشی", default=dict)
    answer_key = models.JSONField("کلید پاسخ", default=dict, blank=True)
    explanation = models.TextField("پاسخ تشریحی", blank=True)

    class Meta:
        verbose_name = "الگوی سؤال"
        verbose_name_plural = "بانک سؤال"
        ordering = ["-updated_at", "-id"]
        indexes = [
            models.Index(fields=["teacher", "type"], name="template_teacher_type"),
            models.Index(
                fields=["teacher", "updated_at"], name="template_teacher_updated"
            ),
        ]

    def __str__(self):
        return f"{self.get_type_display()} — {self.stem[:50]}"
