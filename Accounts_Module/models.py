from django.contrib.auth.models import AbstractUser, BaseUserManager
from django.db import models


class UserManager(BaseUserManager):
    use_in_migrations = True

    def _create_user(self, email, password, **extra_fields):
        if not email:
            raise ValueError("ایمیل الزامی است.")
        email = self.normalize_email(email).lower()
        user = self.model(email=email, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_user(self, email, password=None, **extra_fields):
        extra_fields.setdefault("is_staff", False)
        extra_fields.setdefault("is_superuser", False)
        return self._create_user(email, password, **extra_fields)

    def create_superuser(self, email, password=None, **extra_fields):
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        extra_fields.setdefault("role", User.Role.TEACHER)
        if extra_fields.get("is_staff") is not True:
            raise ValueError("کاربر مدیر باید is_staff=True باشد.")
        if extra_fields.get("is_superuser") is not True:
            raise ValueError("کاربر مدیر باید is_superuser=True باشد.")
        return self._create_user(email, password, **extra_fields)


class User(AbstractUser):
    class Role(models.TextChoices):
        STUDENT = "student", "دانشجو"
        TEACHER = "teacher", "معلم"

    class AvatarTone(models.TextChoices):
        PRIMARY = "primary", "بنفش"
        TEAL = "teal", "فیروزه‌ای"
        AMBER = "amber", "کهربایی"
        ROSE = "rose", "گلبهی"
        VIOLET = "violet", "ارغوانی"

    username = None
    email = models.EmailField("ایمیل", unique=True)
    full_name = models.CharField("نام و نام خانوادگی", max_length=150)
    role = models.CharField(
        "نقش", max_length=10, choices=Role.choices, default=Role.STUDENT
    )
    phone = models.CharField("شماره تماس", max_length=20, blank=True)
    student_code = models.CharField("شماره دانشجویی", max_length=30, blank=True)
    major = models.CharField("رشته", max_length=120, blank=True)
    city = models.CharField("شهر", max_length=80, blank=True)
    birth_date = models.DateField("تاریخ تولد", null=True, blank=True)
    bio = models.TextField("درباره من", blank=True, max_length=600)
    avatar = models.ImageField(
        "عکس پروفایل", upload_to="avatars/%Y/%m/", blank=True
    )
    avatar_tone = models.CharField(
        "رنگ آواتار",
        max_length=10,
        choices=AvatarTone.choices,
        default=AvatarTone.PRIMARY,
    )
    notify_result = models.BooleanField("اعلان کارنامه", default=True)
    notify_exam = models.BooleanField("اعلان آزمون", default=True)
    notify_system = models.BooleanField("اعلان سیستمی", default=True)
    notify_reminder = models.BooleanField("یادآوری", default=True)
    password_changed_at = models.DateTimeField(
        "آخرین تغییر رمز", null=True, blank=True
    )
    updated_at = models.DateTimeField("آخرین ویرایش", auto_now=True)

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = []

    objects = UserManager()

    class Meta:
        verbose_name = "کاربر"
        verbose_name_plural = "کاربران"
        ordering = ["-date_joined"]

    def __str__(self):
        return self.full_name or self.email

    def get_full_name(self):
        return self.full_name or self.email

    def get_short_name(self):
        return (self.full_name or self.email).split(" ")[0]

    @property
    def initials(self):
        parts = [part for part in (self.full_name or "").split() if part]
        if parts:
            return ".".join(part[0] for part in parts[:2])
        return self.email[:1].upper()

    @property
    def avatar_class(self):
        return f"avatar--{self.avatar_tone}" if self.avatar_tone != "primary" else ""

    @property
    def role_label(self):
        return self.get_role_display()

    @property
    def is_teacher(self):
        return self.role == self.Role.TEACHER

    @property
    def is_student(self):
        return self.role == self.Role.STUDENT

    #: Announcements of these kinds can be switched off by the user; security
    #: notices cannot. ``None`` means "no field to check, always deliver".
    NOTIFICATION_FIELDS = {
        "result": "notify_result",
        "exam": "notify_exam",
        "system": "notify_system",
        "reminder": "notify_reminder",
        "security": None,
    }

    def accepts_notification(self, kind):
        field = self.NOTIFICATION_FIELDS.get(kind)
        if field is None:
            return True
        return bool(getattr(self, field, True))


class LoginAttempt(models.Model):
    """A failed authentication attempt, used to throttle brute-force tries."""

    email = models.EmailField("ایمیل", blank=True)
    key_hash = models.CharField("اثر کلید", max_length=64, db_index=True)
    created_at = models.DateTimeField("زمان", auto_now_add=True)

    class Meta:
        verbose_name = "تلاش ناموفق"
        verbose_name_plural = "تلاش‌های ناموفق"
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["key_hash", "created_at"])]

    def __str__(self):
        return f"{self.email or '—'} @ {self.created_at:%Y-%m-%d %H:%M}"
