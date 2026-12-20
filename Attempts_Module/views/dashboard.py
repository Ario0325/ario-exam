"""Student dashboard view."""

from django.utils import timezone
from django.views.generic import TemplateView

from Core_Module.mixins import StudentRequiredMixin
from Exams_Module.selectors import student_dashboard_context


class StudentDashboardView(StudentRequiredMixin, TemplateView):
    template_name = "attempts/student_dashboard.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(student_dashboard_context(self.request.user))
        context["today"] = timezone.localdate()
        context["meta"] = {
            "title": "داشبورد دانشجو | آریو",
            "description": "پنل دانشجو در آریو: آزمون‌های پیش رو، روند نمرات و آخرین نتایج.",
            "robots": "noindex, nofollow",
        }
        context["bookmarks_count"] = self.request.user.bookmarks.count()
        return context
