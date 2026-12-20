import os
import secrets
import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q

CERTIFICATE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"


def new_certificate_code(length=10):
    return "".join(secrets.choice(CERTIFICATE_ALPHABET) for _ in range(length))


def answer_upload_path(instance, filename):
    """Store uploads under an unguessable name.

    ``/media/`` is reachable without authentication in production, so the
    original filename must never end up in the stored path. The original name
    is kept separately in ``Answer.file_name``.
    """
    extension = os.path.splitext(filename)[1].lower()[:10]
    return f"uploads/attempts/{instance.attempt_id}/{uuid.uuid4().hex}{extension}"


class Attempt(models.Model):
    class Status(models.TextChoices):
        IN_PROGRESS = "in_progress", "در حال انجام"
        SUBMITTED = "submitted", "ارسال‌شده"
        GRADED = "graded", "تصحیح‌شده"
        EXPIRED = "expired", "منقضی"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    exam = models.ForeignKey(
        "Exams_Module.Exam",
        verbose_name="آزمون",
        on_delete=models.CASCADE,
        related_name="attempts",
    )
    student = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="دانشجو",
        on_delete=models.CASCADE,
        related_name="attempts",
    )
    attempt_no = models.PositiveSmallIntegerField("شماره‌ی تلاش", default=1)
    status = models.CharField(
        "وضعیت", max_length=20, choices=Status.choices, default=Status.IN_PROGRESS
    )
    started_at = models.DateTimeField("شروع", auto_now_add=True)
    deadline_at = models.DateTimeField("مهلت")
    submitted_at = models.DateTimeField("ارسال", null=True, blank=True)
    question_order = models.JSONField("ترتیب سؤال‌ها", default=list, blank=True)
    option_orders = models.JSONField("ترتیب گزینه‌ها", default=dict, blank=True)
    score = models.DecimalField("نمره", max_digits=7, decimal_places=2, default=0)
    max_score = models.DecimalField(
        "حداکثر نمره", max_digits=7, decimal_places=2, default=0
    )
    needs_review = models.BooleanField("نیازمند بازبینی", default=False)
    revision = models.PositiveIntegerField("نسخه‌ی ذخیره", default=0, editable=False)
    last_client_seq = models.BigIntegerField(
        "آخرین ترتیب کلاینت", default=0, editable=False
    )
    updated_at = models.DateTimeField("آخرین ذخیره", auto_now=True)

    class Meta:
        verbose_name = "تلاش آزمون"
        verbose_name_plural = "تلاش‌های آزمون"
        ordering = ["-started_at"]
        indexes = [
            models.Index(fields=["exam", "student", "status"], name="attempt_exam_student_status"),
            models.Index(fields=["exam", "needs_review"], name="attempt_exam_review"),
            models.Index(fields=["deadline_at"], name="attempt_deadline"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["exam", "student", "attempt_no"],
                name="unique_exam_student_attempt_no",
            ),
            models.UniqueConstraint(
                fields=["exam", "student"],
                condition=Q(status="in_progress"),
                name="unique_active_attempt_per_student_exam",
            ),
        ]

    def __str__(self):
        return f"{self.student} — {self.exam} #{self.attempt_no}"

    @property
    def is_in_progress(self):
        return self.status == self.Status.IN_PROGRESS

    @property
    def percentage(self):
        if not self.max_score:
            return 0
        return round(float(self.score) / float(self.max_score) * 100, 1)

    @property
    def passed(self):
        """Whether the final score clears this exam's own passing threshold."""
        if self.status not in {self.Status.SUBMITTED, self.Status.GRADED}:
            return False
        return self.percentage >= (self.exam.pass_percent or 0)


class Answer(models.Model):
    class GradedBy(models.TextChoices):
        AUTO = "auto", "تصحیح خودکار"
        TEACHER = "teacher", "معلم"
        AI = "ai", "هوش مصنوعی"

    attempt = models.ForeignKey(
        Attempt, verbose_name="تلاش", on_delete=models.CASCADE, related_name="answers"
    )
    question = models.ForeignKey(
        "Questions_Module.Question",
        verbose_name="سؤال",
        on_delete=models.CASCADE,
        related_name="answers",
    )
    response = models.JSONField("پاسخ", default=dict, blank=True)
    file = models.FileField(
        "فایل پاسخ", upload_to=answer_upload_path, null=True, blank=True
    )
    file_name = models.CharField("نام فایل", max_length=255, blank=True)
    file_size = models.PositiveIntegerField("حجم فایل", default=0)
    is_correct = models.BooleanField("درست است؟", null=True, blank=True)
    awarded_points = models.DecimalField(
        "امتیاز کسب‌شده", max_digits=6, decimal_places=2, null=True, blank=True
    )
    feedback = models.TextField("بازخورد", blank=True)
    graded_by = models.CharField(
        "نحوه‌ی تصحیح", max_length=10, choices=GradedBy.choices, blank=True, default=""
    )
    ai_confidence = models.PositiveSmallIntegerField(
        "اطمینان هوش مصنوعی", null=True, blank=True
    )
    flagged = models.BooleanField("علامت‌خورده", default=False)
    updated_at = models.DateTimeField("آخرین ویرایش", auto_now=True)

    class Meta:
        verbose_name = "پاسخ"
        verbose_name_plural = "پاسخ‌ها"
        constraints = [
            models.UniqueConstraint(
                fields=["attempt", "question"], name="unique_attempt_question_answer"
            )
        ]

    def __str__(self):
        return f"{self.attempt} — Q{self.question_id}"


class PracticeSession(models.Model):
    """A low-stakes rehearsal of previously missed questions.

    Deliberately separate from ``Attempt``: practising never changes a score,
    a report card or the number of allowed attempts.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    student = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="دانشجو",
        on_delete=models.CASCADE,
        related_name="practice_sessions",
    )
    exam = models.ForeignKey(
        "Exams_Module.Exam",
        verbose_name="آزمون",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="practice_sessions",
    )
    source_attempt = models.ForeignKey(
        Attempt,
        verbose_name="تلاش مبدأ",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="practice_sessions",
    )
    question_ids = models.JSONField("سؤال‌ها", default=list, blank=True)
    responses = models.JSONField("پاسخ‌ها", default=dict, blank=True)
    results = models.JSONField("نتیجه‌ها", default=dict, blank=True)
    created_at = models.DateTimeField("شروع", auto_now_add=True)
    completed_at = models.DateTimeField("پایان", null=True, blank=True)

    class Meta:
        verbose_name = "جلسه‌ی تمرین"
        verbose_name_plural = "جلسه‌های تمرین"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["student", "created_at"], name="practice_student_created"),
        ]

    def __str__(self):
        return f"تمرین {self.student} — {len(self.question_ids)} سؤال"

    @property
    def total(self):
        return len(self.question_ids or [])

    @property
    def answered_count(self):
        return len(self.results or {})

    @property
    def correct_count(self):
        return sum(1 for row in (self.results or {}).values() if row.get("correct"))

    @property
    def is_complete(self):
        return bool(self.total) and self.answered_count >= self.total


class IntegrityEvent(models.Model):
    """A light-weight exam-integrity signal recorded during an attempt."""

    class Kind(models.TextChoices):
        TAB_HIDDEN = "tab_hidden", "خروج از تب"
        COPY = "copy", "کپی"
        PASTE = "paste", "چسباندن"

    attempt = models.ForeignKey(
        Attempt,
        verbose_name="تلاش",
        on_delete=models.CASCADE,
        related_name="integrity_events",
    )
    kind = models.CharField("نوع رویداد", max_length=20, choices=Kind.choices)
    created_at = models.DateTimeField("زمان", auto_now_add=True)

    class Meta:
        verbose_name = "رویداد یکپارچگی"
        verbose_name_plural = "رویدادهای یکپارچگی"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["attempt", "kind"], name="integrity_attempt_kind"),
        ]

    def __str__(self):
        return f"{self.attempt_id} — {self.get_kind_display()}"


class Certificate(models.Model):
    """A verifiable completion certificate for a passed attempt."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    student = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="دانشجو",
        on_delete=models.CASCADE,
        related_name="certificates",
    )
    exam = models.ForeignKey(
        "Exams_Module.Exam",
        verbose_name="آزمون",
        on_delete=models.CASCADE,
        related_name="certificates",
    )
    attempt = models.OneToOneField(
        Attempt,
        verbose_name="تلاش",
        on_delete=models.CASCADE,
        related_name="certificate",
    )
    code = models.CharField("کد استعلام", max_length=20, unique=True)
    issued_at = models.DateTimeField("تاریخ صدور", auto_now_add=True)

    class Meta:
        verbose_name = "گواهی پایان دوره"
        verbose_name_plural = "گواهی‌های پایان دوره"
        ordering = ["-issued_at"]

    def __str__(self):
        return f"{self.code} — {self.student}"

    def save(self, *args, **kwargs):
        if not self.code:
            candidate = new_certificate_code()
            while Certificate.objects.filter(code=candidate).exclude(pk=self.pk).exists():
                candidate = new_certificate_code()
            self.code = candidate
        super().save(*args, **kwargs)
