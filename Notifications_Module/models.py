from django.conf import settings
from django.db import models


class Notification(models.Model):
    class Kind(models.TextChoices):
        RESULT = "result", "نتیجه"
        EXAM = "exam", "آزمون"
        SYSTEM = "system", "سیستم"
        SECURITY = "security", "امنیت"
        REMINDER = "reminder", "یادآوری"

    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="دریافت‌کننده",
        on_delete=models.CASCADE,
        related_name="notifications",
    )
    kind = models.CharField(
        "نوع", max_length=20, choices=Kind.choices, default=Kind.SYSTEM
    )
    title = models.CharField("عنوان", max_length=180)
    body = models.TextField("متن", blank=True)
    url = models.CharField("لینک", max_length=300, blank=True)
    is_read = models.BooleanField("خوانده‌شده", default=False)
    read_at = models.DateTimeField("زمان خواندن", null=True, blank=True)
    created_at = models.DateTimeField("تاریخ", auto_now_add=True)

    class Meta:
        verbose_name = "اعلان"
        verbose_name_plural = "اعلان‌ها"
        ordering = ["-created_at"]
        indexes = [
            models.Index(
                fields=["recipient", "is_read"], name="notif_recipient_read"
            ),
        ]

    def __str__(self):
        return self.title
