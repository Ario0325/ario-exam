import secrets
import uuid

from django.conf import settings
from django.core.validators import MaxValueValidator
from django.db import models
from django.db.models import Sum
from django.urls import reverse
from django.utils import timezone
from django.utils.text import slugify

from Core_Module.models import TimeStampedModel

ACCESS_CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"


def new_access_code(length=6):
    """Short, unambiguous code a teacher can dictate to a class."""
    return "".join(secrets.choice(ACCESS_CODE_ALPHABET) for _ in range(length))


class Exam(TimeStampedModel):
    class Subject(models.TextChoices):
        MATH = "math", "ریاضی"
        STATISTICS = "statistics", "آمار"
        PROGRAMMING = "programming", "برنامه‌نویسی"
        NETWORK = "network", "شبکه"
        PHYSICS = "physics", "فیزیک"
        CHEMISTRY = "chemistry", "شیمی"
        ENGLISH = "english", "زبان انگلیسی"
        OTHER = "other", "سایر"

    class Level(models.TextChoices):
        INTRO = "intro", "مقدماتی"
        INTERMEDIATE = "intermediate", "متوسط"
        ADVANCED = "advanced", "پیشرفته"

    class Status(models.TextChoices):
        DRAFT = "draft", "پیش‌نویس"
        PUBLISHED = "published", "منتشرشده"
        CLOSED = "closed", "بسته"

    teacher = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="معلم",
        on_delete=models.CASCADE,
        related_name="exams",
    )
    title = models.CharField("عنوان آزمون", max_length=180)
    slug = models.SlugField("شناسه", max_length=200, unique=True, allow_unicode=True)
    description = models.TextField("توضیحات", blank=True)
    subject = models.CharField(
        "درس", max_length=20, choices=Subject.choices, default=Subject.MATH
    )
    level = models.CharField(
        "سطح", max_length=20, choices=Level.choices, default=Level.INTERMEDIATE
    )
    duration_minutes = models.PositiveSmallIntegerField("مدت (دقیقه)", default=45)
    attempts_allowed = models.PositiveSmallIntegerField(
        "تعداد مجاز شرکت", default=1, help_text="۰ یعنی نامحدود"
    )
    shuffle_questions = models.BooleanField("ترتیب تصادفی سؤال‌ها", default=False)
    shuffle_options = models.BooleanField("ترتیب تصادفی گزینه‌ها", default=False)
    show_answers = models.BooleanField("نمایش پاسخ‌ها پس از آزمون", default=True)
    require_all = models.BooleanField("پاسخ به همه‌ی سؤال‌ها الزامی است", default=False)
    status = models.CharField(
        "وضعیت", max_length=10, choices=Status.choices, default=Status.DRAFT
    )
    starts_at = models.DateTimeField("شروع دسترسی", null=True, blank=True)
    ends_at = models.DateTimeField("پایان دسترسی", null=True, blank=True)
    published_at = models.DateTimeField("تاریخ انتشار", null=True, blank=True)
    is_archived = models.BooleanField("در بایگانی", default=False)
    archived_at = models.DateTimeField("تاریخ بایگانی", null=True, blank=True)
    revision = models.PositiveIntegerField("نسخهٔ پیش‌نویس", default=0, editable=False)
    draft_id = models.UUIDField("شناسهٔ ساخت پیش‌نویس", null=True, blank=True, editable=False)
    is_private = models.BooleanField("آزمون خصوصی", default=False)
    access_code = models.CharField("کد ورود", max_length=12, blank=True)
    pass_percent = models.PositiveSmallIntegerField(
        "درصد قبولی",
        default=50,
        validators=[MaxValueValidator(100)],
        help_text="۵۰ یعنی نمره‌ی ۱۰ از ۲۰",
    )
    wrong_penalty = models.PositiveSmallIntegerField(
        "جریمه‌ی پاسخ غلط (درصد)",
        default=0,
        validators=[MaxValueValidator(100)],
        help_text="درصدی از امتیاز سؤال که بابت پاسخ غلط کم می‌شود؛ ۰ یعنی بدون جریمه",
    )
    integrity_monitor = models.BooleanField("پایش یکپارچگی آزمون", default=False)
    classrooms = models.ManyToManyField(
        "Classes_Module.Classroom",
        verbose_name="کلاس‌ها",
        blank=True,
        related_name="exams",
    )

    class Meta:
        verbose_name = "آزمون"
        verbose_name_plural = "آزمون‌ها"
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(fields=["teacher", "draft_id"], name="unique_teacher_draft_id"),
        ]
        indexes = [
            models.Index(fields=["teacher", "status"], name="exam_teacher_status"),
            models.Index(fields=["status", "published_at"], name="exam_status_published"),
            models.Index(fields=["is_archived", "status"], name="exam_archive_status"),
        ]

    def __str__(self):
        return self.title

    def save(self, *args, **kwargs):
        if not self.slug:
            base = slugify(self.title, allow_unicode=True) or "exam"
            candidate = base[:180]
            while Exam.objects.filter(slug=candidate).exclude(pk=self.pk).exists():
                candidate = f"{base[:170]}-{uuid.uuid4().hex[:6]}"
            self.slug = candidate
        if self.status == self.Status.PUBLISHED and not self.published_at:
            self.published_at = timezone.now()
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse("exams:detail", kwargs={"slug": self.slug})

    @property
    def total_points(self):
        annotated = getattr(self, "stat_points", None)
        if annotated is not None:
            return annotated
        return sum(question.points for question in self.questions.all())

    @property
    def question_count(self):
        annotated = getattr(self, "stat_questions", None)
        if annotated is not None:
            return annotated
        return self.questions.count()

    @property
    def cover_class(self):
        return {
            self.Subject.MATH: "cover--math",
            self.Subject.STATISTICS: "cover--stats",
            self.Subject.PROGRAMMING: "cover--python",
            self.Subject.NETWORK: "cover--network",
            self.Subject.PHYSICS: "cover--physics",
            self.Subject.CHEMISTRY: "cover--biology",
            self.Subject.ENGLISH: "cover--english",
            self.Subject.OTHER: "cover--literature",
        }.get(self.subject, "cover--math")

    @property
    def cover_icon(self):
        return {
            self.Subject.MATH: "i-hash",
            self.Subject.STATISTICS: "i-bar-chart",
            self.Subject.PROGRAMMING: "i-command",
            self.Subject.NETWORK: "i-globe",
            self.Subject.PHYSICS: "i-zap",
            self.Subject.CHEMISTRY: "i-layers",
            self.Subject.ENGLISH: "i-globe",
            self.Subject.OTHER: "i-align-left",
        }.get(self.subject, "i-hash")

    @property
    def participant_count(self):
        annotated = getattr(self, "stat_participants", None)
        if annotated is not None:
            return annotated
        return (
            self.attempts.filter(
                status__in=[
                    "submitted",
                    "graded",
                ]
            )
            .values("student_id")
            .distinct()
            .count()
        )

    @property
    def has_attempts(self):
        return self.attempts.exists()

    @property
    def pass_score_20(self):
        return round(self.pass_percent / 5, 1)

    @property
    def is_class_only(self):
        """True when the exam is limited to one or more classrooms."""
        annotated = getattr(self, "stat_classrooms", None)
        if annotated is not None:
            return bool(annotated)
        return self.classrooms.exists()

    def extra_attempts_for(self, student):
        if not student or not getattr(student, "pk", None):
            return 0
        total = ExtraAttemptGrant.objects.filter(exam=self, student=student).aggregate(
            total=Sum("extra_attempts")
        )["total"]
        return total or 0

    def attempts_limit_for(self, student):
        """Allowed attempts for one student; ``None`` means unlimited."""
        if not self.attempts_allowed:
            return None
        return self.attempts_allowed + self.extra_attempts_for(student)

    @property
    def is_open(self):
        if self.is_archived:
            return False
        if self.status != self.Status.PUBLISHED:
            return False
        now = timezone.now()
        if self.starts_at and now < self.starts_at:
            return False
        if self.ends_at and now > self.ends_at:
            return False
        return True


class ExtraAttemptGrant(TimeStampedModel):
    """Extra attempts a teacher gives to one student in one exam."""

    exam = models.ForeignKey(
        Exam,
        verbose_name="آزمون",
        on_delete=models.CASCADE,
        related_name="extra_grants",
    )
    student = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="دانشجو",
        on_delete=models.CASCADE,
        related_name="extra_grants",
    )
    extra_attempts = models.PositiveSmallIntegerField("فرصت اضافه", default=1)
    note = models.CharField("یادداشت", max_length=200, blank=True)
    granted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="اعطاکننده",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )

    class Meta:
        verbose_name = "فرصت مجدد"
        verbose_name_plural = "فرصت‌های مجدد"
        constraints = [
            models.UniqueConstraint(
                fields=["exam", "student"], name="unique_exam_student_extra_grant"
            )
        ]

    def __str__(self):
        return f"{self.student} +{self.extra_attempts} → {self.exam}"


class Bookmark(models.Model):
    student = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="دانشجو",
        on_delete=models.CASCADE,
        related_name="bookmarks",
    )
    exam = models.ForeignKey(
        Exam, verbose_name="آزمون", on_delete=models.CASCADE, related_name="bookmarks"
    )
    created_at = models.DateTimeField("تاریخ", auto_now_add=True)

    class Meta:
        verbose_name = "نشان‌شده"
        verbose_name_plural = "نشان‌شده‌ها"
        constraints = [
            models.UniqueConstraint(
                fields=["student", "exam"], name="unique_student_exam_bookmark"
            )
        ]

    def __str__(self):
        return f"{self.student} → {self.exam}"
