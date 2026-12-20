import secrets

from django.conf import settings
from django.db import models

from Core_Module.models import TimeStampedModel

# Ambiguous glyphs (0/O, 1/I/L) are left out so a code read aloud or copied by
# hand still works.
CLASS_CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"


def new_class_code(length=6):
    return "".join(secrets.choice(CLASS_CODE_ALPHABET) for _ in range(length))


class Classroom(TimeStampedModel):
    teacher = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="معلم",
        on_delete=models.CASCADE,
        related_name="classrooms",
    )
    name = models.CharField("نام کلاس", max_length=120)
    code = models.CharField("کد عضویت", max_length=10, unique=True, blank=True)
    description = models.TextField("توضیحات", blank=True)
    is_archived = models.BooleanField("در بایگانی", default=False)

    class Meta:
        verbose_name = "کلاس"
        verbose_name_plural = "کلاس‌ها"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["teacher", "is_archived"], name="classroom_teacher_archived"),
        ]

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if not self.code:
            candidate = new_class_code()
            while Classroom.objects.filter(code=candidate).exclude(pk=self.pk).exists():
                candidate = new_class_code()
            self.code = candidate
        self.code = self.code.strip().upper()
        super().save(*args, **kwargs)

    @property
    def member_count(self):
        annotated = getattr(self, "stat_members", None)
        if annotated is not None:
            return annotated
        return self.memberships.count()

    @property
    def exam_count(self):
        annotated = getattr(self, "stat_exams", None)
        if annotated is not None:
            return annotated
        return self.exams.count()


class Membership(models.Model):
    classroom = models.ForeignKey(
        Classroom,
        verbose_name="کلاس",
        on_delete=models.CASCADE,
        related_name="memberships",
    )
    student = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="دانشجو",
        on_delete=models.CASCADE,
        related_name="class_memberships",
    )
    joined_at = models.DateTimeField("تاریخ عضویت", auto_now_add=True)

    class Meta:
        verbose_name = "عضویت کلاس"
        verbose_name_plural = "عضویت‌های کلاس"
        ordering = ["-joined_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["classroom", "student"], name="unique_classroom_student"
            )
        ]
        indexes = [
            models.Index(fields=["student", "classroom"], name="membership_student_class"),
        ]

    def __str__(self):
        return f"{self.student} → {self.classroom}"
