from django import forms
from django.contrib.auth import authenticate, get_user_model
from django.contrib.auth.forms import (
    PasswordChangeForm,
    PasswordResetForm,
    SetPasswordForm,
)
from django.core.exceptions import ValidationError
from django.utils import timezone

from Core_Module.templatetags.ario import fa_digits

from . import throttle

try:
    import jdatetime
except ImportError:  # pragma: no cover
    jdatetime = None

User = get_user_model()


class LoginForm(forms.Form):
    email = forms.EmailField(
        label="ایمیل",
        widget=forms.EmailInput(
            attrs={
                "class": "input",
                "id": "loginEmail",
                "autocomplete": "email",
                "placeholder": "name@example.com",
                "dir": "ltr",
                "required": True,
            }
        ),
    )
    password = forms.CharField(
        label="رمز عبور",
        widget=forms.PasswordInput(
            attrs={
                "class": "input",
                "id": "loginPassword",
                "autocomplete": "current-password",
                "placeholder": "رمز عبور خود را وارد کنید",
                "required": True,
            }
        ),
    )
    remember = forms.BooleanField(label="من را به خاطر بسپار", required=False)

    error_messages = {
        "invalid_login": "ایمیل یا رمز عبور نادرست است.",
        "inactive": "این حساب غیرفعال شده است.",
        "locked": "چند تلاش ناموفق پشت سر هم داشتید؛ برای محافظت از حساب موقتاً متوقف شدید.",
    }

    def __init__(self, request=None, *args, **kwargs):
        self.request = request
        self.user_cache = None
        super().__init__(*args, **kwargs)

    def clean(self):
        cleaned = super().clean()
        email = cleaned.get("email")
        password = cleaned.get("password")
        if email and password:
            ip = throttle.client_ip(self.request)
            key = throttle.key_for(email, ip)
            if throttle.is_blocked(key):
                minutes = max(1, -(-throttle.retry_after(key) // 60))
                raise ValidationError(
                    f"{self.error_messages['locked']} حدود {fa_digits(minutes)} دقیقه دیگر دوباره تلاش کنید.",
                    code="locked",
                )
            self.user_cache = authenticate(
                self.request, username=email, password=password
            )
            if self.user_cache is None:
                throttle.record(email, ip)
                raise ValidationError(
                    self.error_messages["invalid_login"], code="invalid_login"
                )
            if not self.user_cache.is_active:
                raise ValidationError(
                    self.error_messages["inactive"], code="inactive"
                )
            throttle.reset(email, ip)
        return cleaned

    def get_user(self):
        return self.user_cache


class RegisterForm(forms.ModelForm):
    password = forms.CharField(
        label="رمز عبور",
        min_length=8,
        widget=forms.PasswordInput(
            attrs={
                "class": "input",
                "id": "registerPassword",
                "autocomplete": "new-password",
                "placeholder": "حداقل ۸ نویسه",
                "required": True,
                "data-pw-meter": "true",
            }
        ),
    )
    confirm = forms.CharField(
        label="تکرار رمز عبور",
        widget=forms.PasswordInput(
            attrs={
                "class": "input",
                "id": "registerConfirm",
                "autocomplete": "new-password",
                "placeholder": "رمز عبور را دوباره وارد کن",
                "required": True,
            }
        ),
    )
    terms = forms.BooleanField(
        label="قوانین استفاده را می‌پذیرم",
        error_messages={"required": "برای ادامه باید قوانین را بپذیرید."},
    )

    class Meta:
        model = User
        fields = ("full_name", "email", "role")
        widgets = {
            "full_name": forms.TextInput(
                attrs={
                    "class": "input",
                    "id": "registerName",
                    "autocomplete": "name",
                    "placeholder": "مثلاً سارا رضایی",
                    "required": True,
                }
            ),
            "email": forms.EmailInput(
                attrs={
                    "class": "input",
                    "id": "registerEmail",
                    "autocomplete": "email",
                    "placeholder": "name@example.com",
                    "dir": "ltr",
                    "required": True,
                }
            ),
            "role": forms.RadioSelect(),
        }

    def __init__(self, request=None, *args, **kwargs):
        self.request = request
        super().__init__(*args, **kwargs)
        self.fields["role"].initial = User.Role.STUDENT

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise ValidationError("این ایمیل قبلاً ثبت شده است.")
        return email

    def clean(self):
        cleaned = super().clean()
        if self.request is not None and throttle.is_blocked(
            throttle.key_for("", throttle.client_ip(self.request))
        ):
            self.add_error(
                None,
                "درخواست‌های ثبت‌نام از این نشانی زیاد شده است؛ کمی بعد دوباره تلاش کنید.",
            )
        password = cleaned.get("password")
        confirm = cleaned.get("confirm")
        if password and confirm and password != confirm:
            self.add_error("confirm", "رمز عبور و تکرار آن یکسان نیستند.")
        if password:
            from django.contrib.auth.password_validation import validate_password

            try:
                validate_password(password, self.instance)
            except ValidationError as error:
                self.add_error("password", error)
        return cleaned

    def save(self, commit=True):
        user = super().save(commit=False)
        user.email = self.cleaned_data["email"]
        user.set_password(self.cleaned_data["password"])
        if commit:
            user.save()
        return user


class JalaliDateWidget(forms.TextInput):
    def format_value(self, value):
        if value and jdatetime is not None:
            value = jdatetime.date.fromgregorian(date=value).strftime("%Y/%m/%d")
        return super().format_value(value)


class JalaliDateField(forms.DateField):
    widget = JalaliDateWidget(
        attrs={"class": "input", "id": "profileBirth", "placeholder": "۱۳۸۲/۰۵/۱۲"}
    )

    def __init__(self, *args, **kwargs):
        kwargs.setdefault("required", False)
        super().__init__(*args, **kwargs)

    def to_python(self, value):
        if not value or not str(value).strip():
            return None
        if jdatetime is None:
            return super().to_python(value)
        text = str(value).translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789"))
        text = text.replace("-", "/")
        try:
            year, month, day = [int(part) for part in text.split("/")]
            return jdatetime.date(year, month, day).togregorian()
        except (ValueError, TypeError) as error:
            raise ValidationError("تاریخ تولد را به شکل ۱۳۸۲/۰۵/۱۲ وارد کنید.") from error


class ProfileForm(forms.ModelForm):
    birth_date = JalaliDateField(label="تاریخ تولد")

    class Meta:
        model = User
        fields = (
            "full_name",
            "email",
            "student_code",
            "major",
            "city",
            "birth_date",
            "bio",
            "avatar",
        )
        widgets = {
            "avatar": forms.ClearableFileInput(
                attrs={
                    "class": "input",
                    "id": "avatarInput",
                    "accept": "image/png,image/jpeg,image/webp",
                }
            ),
            "full_name": forms.TextInput(attrs={"class": "input", "id": "profileName"}),
            "email": forms.EmailInput(attrs={"class": "input", "id": "profileEmail", "dir": "ltr"}),
            "student_code": forms.TextInput(attrs={"class": "input", "id": "profileStudentId", "dir": "ltr"}),
            "major": forms.TextInput(attrs={"class": "input", "id": "profileMajor"}),
            "city": forms.TextInput(attrs={"class": "input", "id": "profileCity"}),
            "bio": forms.Textarea(attrs={"class": "textarea", "id": "profileBio", "rows": 4, "maxlength": 600}),
        }

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email__iexact=email).exclude(pk=self.instance.pk).exists():
            raise ValidationError("این ایمیل برای حساب دیگری ثبت شده است.")
        return email

    def clean_avatar(self):
        avatar = self.cleaned_data.get("avatar")
        if avatar and getattr(avatar, "size", 0) > 2 * 1024 * 1024:
            raise ValidationError("حجم عکس باید کمتر از ۲ مگابایت باشد.")
        return avatar


class NotificationPrefsForm(forms.ModelForm):
    """The four switchable notification kinds.

    Security notices are deliberately absent: ``User.accepts_notification``
    always delivers them, so offering a switch would be a lie.
    """

    class Meta:
        model = User
        fields = (
            "notify_reminder",
            "notify_result",
            "notify_exam",
            "notify_system",
        )

    @property
    def enabled_count(self):
        source = self.cleaned_data if self.is_bound and self.is_valid() else self.instance
        return sum(1 for name in self.Meta.fields if getattr(source, name, False))


class ArioPasswordResetForm(PasswordResetForm):
    email = forms.EmailField(
        label="ایمیل حساب",
        widget=forms.EmailInput(
            attrs={
                "class": "input",
                "id": "forgotEmail",
                "autocomplete": "email",
                "placeholder": "name@example.com",
                "dir": "ltr",
                "required": True,
            }
        ),
    )


class SettingsPasswordForm(PasswordChangeForm):
    old_password = forms.CharField(
        label="رمز فعلی",
        widget=forms.PasswordInput(attrs={"class": "input", "id": "currentPassword"}),
    )
    new_password1 = forms.CharField(
        label="رمز جدید",
        widget=forms.PasswordInput(attrs={"class": "input", "id": "newPassword"}),
    )
    new_password2 = forms.CharField(
        label="تکرار رمز جدید",
        widget=forms.PasswordInput(attrs={"class": "input", "id": "confirmPassword"}),
    )

    def save(self, **kwargs):
        user = super().save(**kwargs)
        User.objects.filter(pk=user.pk).update(password_changed_at=timezone.now())
        return user


class ArioSetPasswordForm(SetPasswordForm):
    def save(self, commit=True):
        user = super().save(commit=commit)
        User.objects.filter(pk=user.pk).update(password_changed_at=timezone.now())
        return user
