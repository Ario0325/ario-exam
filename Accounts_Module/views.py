from django.contrib import messages
from django.contrib.auth import login, logout, update_session_auth_hash
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.views import LoginView, PasswordResetView
from django.shortcuts import redirect, render
from django.urls import reverse_lazy
from django.views import View
from django.views.generic import FormView

from . import throttle
from .forms import (
    ArioPasswordResetForm,
    LoginForm,
    NotificationPrefsForm,
    ProfileForm,
    RegisterForm,
    SettingsPasswordForm,
)


class ArioLoginView(LoginView):
    template_name = "accounts/login.html"
    authentication_form = LoginForm
    redirect_authenticated_user = True

    def get_success_url(self):
        messages.success(self.request, "خوش برگشتی! پنل شخصی‌ات آماده است.")
        if self.request.user.is_teacher:
            return reverse_lazy("exams:teacher_dashboard")
        return reverse_lazy("attempts:student_dashboard")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["meta"] = {
            "title": "ورود به حساب | آریو",
            "description": "به حساب آریو وارد شوید و به آزمون‌ها، کارنامه‌ها و پنل شخصی خود دسترسی داشته باشید.",
            "robots": "noindex, follow",
        }
        return context


class RegisterView(FormView):
    template_name = "accounts/register.html"
    form_class = RegisterForm
    success_url = reverse_lazy("attempts:student_dashboard")

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            return redirect(
                "exams:teacher_dashboard"
                if request.user.is_teacher
                else "attempts:student_dashboard"
            )
        return super().dispatch(request, *args, **kwargs)

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["request"] = self.request
        return kwargs

    def form_invalid(self, form):
        throttle.record("", throttle.client_ip(self.request))
        return super().form_invalid(form)

    def form_valid(self, form):
        user = form.save()
        login(self.request, user)
        throttle.reset("", throttle.client_ip(self.request))
        messages.success(self.request, "حساب شما ساخته شد. به آریو خوش آمدی!")
        return redirect(
            "exams:teacher_dashboard"
            if user.is_teacher
            else "attempts:student_dashboard"
        )

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["meta"] = {
            "title": "ساخت حساب رایگان | آریو",
            "description": "در آریو حساب رایگان بسازید؛ به‌عنوان دانشجو در آزمون‌ها شرکت کنید یا به‌عنوان معلم آزمون بسازید.",
            "robots": "noindex, follow",
        }
        return context


class ArioLogoutView(View):
    def post(self, request):
        logout(request)
        messages.info(request, "از حساب خود خارج شدید.")
        return redirect("core:home")

    def get(self, request):
        return redirect("core:home")


class ArioPasswordResetView(PasswordResetView):
    template_name = "accounts/forgot_password.html"
    form_class = ArioPasswordResetForm
    email_template_name = "accounts/emails/password_reset_email.txt"
    subject_template_name = "accounts/emails/password_reset_subject.txt"
    success_url = reverse_lazy("accounts:password_reset_done")

    @staticmethod
    def _throttle_email(email):
        # A separate namespace keeps reset throttling independent of login
        # throttling for the same address.
        return f"reset:{(email or '').strip().lower()}"

    def post(self, request, *args, **kwargs):
        key = throttle.key_for(
            self._throttle_email(request.POST.get("email", "")),
            throttle.client_ip(request),
        )
        if throttle.is_blocked(key):
            # Same destination as a real success: probing accounts tells the
            # caller nothing, and no mail is sent.
            return redirect(self.success_url)
        return super().post(request, *args, **kwargs)

    def form_valid(self, form):
        email = form.cleaned_data.get("email", "")
        # Record every request (known or unknown address) so a known mailbox
        # cannot be flooded with reset mails from one client.
        throttle.record(self._throttle_email(email), throttle.client_ip(self.request))
        return super().form_valid(form)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["meta"] = {
            "title": "بازیابی رمز عبور | آریو",
            "description": "برای بازیابی رمز عبور آریو، ایمیل حساب خود را وارد کنید.",
            "robots": "noindex, follow",
        }
        return context


class SettingsView(LoginRequiredMixin, View):
    template_name = "accounts/settings.html"

    def get(self, request):
        return render(
            request,
            self.template_name,
            self._context(request, profile_form=ProfileForm(instance=request.user)),
        )

    def post(self, request):
        action = request.POST.get("action", "profile")
        if action == "password":
            form = SettingsPasswordForm(user=request.user, data=request.POST)
            if form.is_valid():
                form.save()
                update_session_auth_hash(request, request.user)
                messages.success(request, "رمز عبور با موفقیت تغییر کرد.")
                return redirect("accounts:settings")
            messages.error(request, "تغییر رمز انجام نشد؛ خطاها را بررسی کنید.")
            return render(
                request,
                self.template_name,
                self._context(
                    request,
                    profile_form=ProfileForm(instance=request.user),
                    password_form=form,
                    open_password_modal=True,
                ),
            )

        if action == "notifications":
            form = NotificationPrefsForm(request.POST, instance=request.user)
            if form.is_valid():
                form.save()
                messages.success(request, "ترجیحات اعلان ذخیره شد.")
            else:
                messages.error(request, "ترجیحات اعلان ذخیره نشد؛ دوباره تلاش کن.")
            return redirect("accounts:settings")

        if action == "delete":
            if request.POST.get("confirm", "").strip() != "حذف":
                messages.error(request, "برای حذف حساب باید عبارت «حذف» را وارد کنید.")
                return redirect("accounts:settings")
            user = request.user
            logout(request)
            user.delete()
            messages.success(request, "حساب شما حذف شد.")
            return redirect("core:home")

        if request.POST.get("remove_avatar") == "1":
            request.user.avatar.delete(save=False)
            request.user.avatar = ""
            request.user.save(update_fields=["avatar"])
            messages.success(request, "عکس پروفایل حذف شد.")

        form = ProfileForm(request.POST, request.FILES, instance=request.user)
        if form.is_valid():
            form.save()
            messages.success(request, "پروفایل با موفقیت به‌روزرسانی شد.")
            return redirect("accounts:settings")
        messages.error(request, "ذخیره‌ی پروفایل انجام نشد؛ خطاها را بررسی کنید.")
        return render(
            request,
            self.template_name,
            self._context(request, profile_form=form),
        )

    def _context(self, request, **extra):
        context = {
            "meta": {
                "title": "تنظیمات حساب | آریو",
                "description": "تنظیمات حساب کاربری آریو: پروفایل، ظاهر، اعلان‌ها و امنیت.",
                "robots": "noindex, nofollow",
            },
            "password_form": SettingsPasswordForm(user=request.user),
            "prefs_form": NotificationPrefsForm(instance=request.user),
            "open_password_modal": False,
        }
        context.update(extra)
        return context
