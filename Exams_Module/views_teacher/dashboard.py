"""Teacher dashboard view."""

from django.utils import timezone
from django.views.generic import TemplateView

from Core_Module.mixins import TeacherRequiredMixin
from Exams_Module.selectors import teacher_dashboard_context


class TeacherDashboardView(TeacherRequiredMixin, TemplateView):
    template_name = "exams/teacher_dashboard.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(
            teacher_dashboard_context(
                self.request.user,
                self.request.GET.get("page"),
                self.request.GET.get("view"),
            )
        )
        context["today"] = timezone.localdate()
        context["meta"] = {
            "title": "داشبورد معلم | آریو",
            "description": "پنل معلم آریو: آزمون‌های من، پاسخ‌های تازه و وضعیت تصحیح.",
            "robots": "noindex, nofollow",
        }
        return context
