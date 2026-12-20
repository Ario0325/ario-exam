from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views import View
from django.views.generic import TemplateView

from Accounts_Module import throttle
from Attempts_Module.models import Attempt
from Core_Module.mixins import StudentRequiredMixin, TeacherRequiredMixin
from Exams_Module.models import Exam
from Exams_Module.selectors import with_exam_stats
from Notifications_Module.models import Notification
from Notifications_Module.services import notify

from .models import Classroom, Membership

NAME_MAX = 120
DESCRIPTION_MAX = 600
ANNOUNCE_MAX = 500


def normalize_class_code(raw):
    return "".join(ch for ch in str(raw or "").strip().upper() if ch.isalnum())[:10]


def _safe_next(request, target):
    if not target:
        return ""
    if url_has_allowed_host_and_scheme(
        target, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        return target
    return ""


class TeacherClassListView(TeacherRequiredMixin, TemplateView):
    template_name = "classes/teacher_list.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        classrooms = list(
            Classroom.objects.filter(teacher=self.request.user).order_by(
                "is_archived", "-created_at"
            )
        )
        for classroom in classrooms:
            classroom.stat_members = classroom.memberships.count()
            classroom.stat_exams = classroom.exams.count()
        context.update(
            {
                "classrooms": classrooms,
                "active_count": len([item for item in classrooms if not item.is_archived]),
                "student_total": Membership.objects.filter(
                    classroom__teacher=self.request.user
                )
                .values("student_id")
                .distinct()
                .count(),
                "exam_total": Exam.objects.filter(
                    teacher=self.request.user, classrooms__isnull=False
                )
                .distinct()
                .count(),
                "meta": {
                    "title": "کلاس‌ها و گروه‌ها | آریو",
                    "description": "کلاس بساز، کد عضویت بده و آزمون‌ها را به گروه‌های دانشجویان اختصاص بده.",
                    "robots": "noindex, nofollow",
                },
            }
        )
        return context


class ClassCreateView(TeacherRequiredMixin, View):
    def post(self, request):
        name = " ".join((request.POST.get("name") or "").split())[:NAME_MAX]
        description = (request.POST.get("description") or "").strip()[:DESCRIPTION_MAX]
        if len(name) < 2:
            messages.error(request, "نام کلاس را بنویس (حداقل ۲ نویسه).")
            return redirect("classes:teacher_list")
        classroom = Classroom.objects.create(
            teacher=request.user, name=name, description=description
        )
        messages.success(
            request,
            f"کلاس «{classroom.name}» ساخته شد؛ کد عضویت: {classroom.code}",
        )
        return redirect("classes:detail", pk=classroom.pk)


class ClassJoinView(StudentRequiredMixin, View):
    template_name = "classes/join.html"

    def _context(self, request, next_url="", entered=""):
        memberships = list(
            Membership.objects.filter(student=request.user)
            .select_related("classroom")
            .order_by("-joined_at")
        )
        for membership in memberships:
            membership.classroom.stat_members = membership.classroom.memberships.count()
            membership.classroom.stat_exams = (
                membership.classroom.exams.filter(
                    status=Exam.Status.PUBLISHED, is_archived=False
                ).count()
            )
        return {
            "memberships": memberships,
            "next": next_url,
            "entered_code": entered,
            "meta": {
                "title": "کلاس‌های من | آریو",
                "description": "با کد عضویت به کلاس معلم بپیوند و آزمون‌های کلاس را ببین.",
                "robots": "noindex, nofollow",
            },
        }

    def get(self, request):
        next_url = _safe_next(request, request.GET.get("next"))
        return render(request, self.template_name, self._context(request, next_url))

    def post(self, request):
        next_url = _safe_next(
            request, request.POST.get("next") or request.GET.get("next")
        )
        ip = throttle.client_ip(request)
        throttle_email = "class-join"
        throttle_key = throttle.key_for(throttle_email, ip)
        if throttle.is_blocked(throttle_key):
            messages.error(
                request,
                "تلاش‌های ناموفق برای عضویت زیاد بوده است؛ کمی بعد دوباره امتحان کن.",
            )
            return render(
                request, self.template_name, self._context(request, next_url)
            )
        entered = normalize_class_code(request.POST.get("code"))
        classroom = (
            Classroom.objects.filter(code=entered, is_archived=False).first()
            if entered
            else None
        )
        if classroom is None:
            throttle.record(throttle_email, ip)
            messages.error(
                request,
                "کدی با این مشخصات پیدا نشد؛ کد عضویت را از معلم کلاس بگیر و دوباره وارد کن.",
            )
            return render(
                request,
                self.template_name,
                self._context(request, next_url, entered),
            )
        throttle.reset(throttle_email, ip)
        membership, created = Membership.objects.get_or_create(
            classroom=classroom, student=request.user
        )
        if created:
            notify(
                classroom.teacher,
                f"عضو تازه در کلاس «{classroom.name}»",
                f"{request.user.full_name or request.user.email} با کد عضویت به کلاس پیوست.",
                kind=Notification.Kind.SYSTEM,
                url=reverse("classes:detail", args=[classroom.pk]),
            )
            messages.success(request, f"به کلاس «{classroom.name}» پیوستی.")
        else:
            messages.info(request, f"از قبل عضو کلاس «{classroom.name}» هستی.")
        if next_url:
            return redirect(next_url)
        return redirect("classes:detail", pk=classroom.pk)


class ClassDetailView(LoginRequiredMixin, TemplateView):
    template_name = "classes/detail.html"

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return super().dispatch(request, *args, **kwargs)
        self.classroom = get_object_or_404(
            Classroom.objects.select_related("teacher"), pk=kwargs["pk"]
        )
        user = request.user
        self.is_owner = bool(user.is_superuser or self.classroom.teacher_id == user.pk)
        self.is_member = bool(
            user.is_student
            and Membership.objects.filter(
                classroom=self.classroom, student=user
            ).exists()
        )
        if not (self.is_owner or self.is_member):
            raise PermissionDenied("به این کلاس دسترسی ندارید.")
        return super().dispatch(request, *args, **kwargs)

    def _teacher_context(self, request):
        classroom = self.classroom
        memberships = list(
            Membership.objects.filter(classroom=classroom)
            .select_related("student")
            .order_by("student__full_name", "student__email")
        )
        exams = list(
            with_exam_stats(classroom.exams.select_related("teacher")).order_by(
                "-created_at"
            )
        )
        member_ids = [item.student_id for item in memberships]
        finished = list(
            Attempt.objects.filter(
                exam_id__in=[exam.pk for exam in exams],
                student_id__in=member_ids,
            )
            .exclude(status=Attempt.Status.IN_PROGRESS)
            .select_related("exam", "student")
        )
        exam_stats = []
        for exam in exams:
            rows = [item for item in finished if item.exam_id == exam.pk]
            passed = len([item for item in rows if item.passed])
            exam_stats.append(
                {
                    "exam": exam,
                    "participants": len({item.student_id for item in rows}),
                    "attempts": len(rows),
                    "average": (
                        round(sum(item.percentage for item in rows) / len(rows), 1)
                        if rows
                        else 0
                    ),
                    "passed": passed,
                    "pass_rate": round(passed / len(rows) * 100) if rows else 0,
                }
            )
        member_rows = []
        for membership in memberships:
            student = membership.student
            rows = [item for item in finished if item.student_id == student.pk]
            stamps = [
                item.submitted_at or item.started_at for item in rows
            ]
            member_rows.append(
                {
                    "membership": membership,
                    "student": student,
                    "attempts": len(rows),
                    "average": (
                        round(sum(item.percentage for item in rows) / len(rows), 1)
                        if rows
                        else 0
                    ),
                    "passed": sum(1 for item in rows if item.passed),
                    "last_active": max(stamps) if stamps else None,
                }
            )
        assigned_ids = {exam.pk for exam in exams}
        available_exams = list(
            Exam.objects.filter(teacher=classroom.teacher)
            .exclude(pk__in=assigned_ids)
            .order_by("-created_at")
        )
        overall_average = (
            round(sum(item.percentage for item in finished) / len(finished), 1)
            if finished
            else 0
        )
        overall_passed = len([item for item in finished if item.passed])
        return {
            "is_owner": True,
            "classroom": classroom,
            "member_rows": member_rows,
            "member_count": len(memberships),
            "exam_stats": exam_stats,
            "available_exams": available_exams,
            "overall_average": overall_average,
            "overall_pass_rate": (
                round(overall_passed / len(finished) * 100) if finished else 0
            ),
            "attempt_total": len(finished),
            "meta": {
                "title": f"کلاس {classroom.name} | آریو",
                "description": "مدیریت اعضا، آزمون‌ها و گزارش عملکرد کلاس.",
                "robots": "noindex, nofollow",
            },
        }

    def _student_context(self, request):
        classroom = self.classroom
        exams = list(
            with_exam_stats(
                Exam.objects.filter(
                    classrooms=classroom,
                    status=Exam.Status.PUBLISHED,
                    is_archived=False,
                    is_private=False,
                ).select_related("teacher")
            ).order_by("starts_at", "published_at")
        )
        latest = {}
        for attempt in (
            Attempt.objects.filter(student=request.user, exam__in=exams)
            .exclude(status=Attempt.Status.IN_PROGRESS)
            .order_by("started_at")
        ):
            latest[attempt.exam_id] = attempt
        exam_rows = [{"exam": exam, "attempt": latest.get(exam.pk)} for exam in exams]
        return {
            "is_owner": False,
            "classroom": classroom,
            "exam_rows": exam_rows,
            "exam_total": len(exams),
            "classmate_count": max(0, classroom.memberships.count()),
            "meta": {
                "title": f"کلاس {classroom.name} | آریو",
                "description": "آزمون‌های کلاس تو و وضعیت شرکت در آن‌ها.",
                "robots": "noindex, nofollow",
            },
        }

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        if self.is_owner:
            context.update(self._teacher_context(self.request))
        else:
            context.update(self._student_context(self.request))
        return context


class _OwnerClassAction(TeacherRequiredMixin, View):
    """Shared guard: only the teacher who owns the classroom may act on it."""

    def get_classroom(self, request, pk):
        classroom = get_object_or_404(Classroom, pk=pk)
        if classroom.teacher_id != request.user.pk and not request.user.is_superuser:
            raise PermissionDenied("این کلاس متعلق به شما نیست.")
        return classroom


class ClassArchiveView(_OwnerClassAction):
    def post(self, request, pk):
        classroom = self.get_classroom(request, pk)
        classroom.is_archived = not classroom.is_archived
        classroom.save(update_fields=["is_archived", "updated_at"])
        messages.success(
            request,
            "کلاس بایگانی شد." if classroom.is_archived else "کلاس از بایگانی خارج شد.",
        )
        return redirect("classes:detail", pk=classroom.pk)


class ClassRemoveMemberView(_OwnerClassAction):
    def post(self, request, pk, student_id):
        classroom = self.get_classroom(request, pk)
        membership = get_object_or_404(
            Membership.objects.select_related("student"),
            classroom=classroom,
            student_id=student_id,
        )
        student = membership.student
        membership.delete()
        notify(
            student,
            f"از کلاس «{classroom.name}» حذف شدی",
            "دیگر به آزمون‌های مخصوص این کلاس دسترسی نداری.",
            kind=Notification.Kind.SYSTEM,
            url=reverse("classes:join"),
        )
        messages.success(
            request, f"{student.full_name or student.email} از کلاس حذف شد."
        )
        return redirect("classes:detail", pk=classroom.pk)


class ClassAssignExamView(_OwnerClassAction):
    def post(self, request, pk):
        classroom = self.get_classroom(request, pk)
        try:
            exam_id = int(request.POST.get("exam"))
        except (TypeError, ValueError):
            messages.error(request, "آزمون انتخاب‌شده معتبر نیست.")
            return redirect("classes:detail", pk=classroom.pk)
        exam = get_object_or_404(Exam, pk=exam_id, teacher=classroom.teacher)
        if classroom in exam.classrooms.all():
            messages.info(request, "این آزمون از قبل به این کلاس اختصاص داده شده است.")
            return redirect("classes:detail", pk=classroom.pk)
        exam.classrooms.add(classroom)
        if exam.status == Exam.Status.PUBLISHED and not exam.is_archived and not exam.is_private:
            for membership in classroom.memberships.select_related("student"):
                notify(
                    membership.student,
                    f"آزمون تازه در کلاس «{classroom.name}»",
                    f"آزمون «{exam.title}» برای کلاس تو در دسترس قرار گرفت.",
                    kind=Notification.Kind.EXAM,
                    url=reverse("exams:detail", kwargs={"slug": exam.slug}),
                )
        messages.success(request, f"آزمون «{exam.title}» به کلاس اختصاص یافت.")
        return redirect("classes:detail", pk=classroom.pk)


class ClassUnassignExamView(_OwnerClassAction):
    def post(self, request, pk, exam_id):
        classroom = self.get_classroom(request, pk)
        exam = get_object_or_404(Exam, pk=exam_id, teacher=classroom.teacher)
        exam.classrooms.remove(classroom)
        messages.success(request, f"آزمون «{exam.title}» از این کلاس برداشته شد.")
        return redirect("classes:detail", pk=classroom.pk)


class ClassAnnounceView(_OwnerClassAction):
    def post(self, request, pk):
        classroom = self.get_classroom(request, pk)
        body = (request.POST.get("message") or "").strip()[:ANNOUNCE_MAX]
        if len(body) < 2:
            messages.error(request, "متن پیام را بنویس.")
            return redirect("classes:detail", pk=classroom.pk)
        sent = 0
        for membership in classroom.memberships.select_related("student"):
            notify(
                membership.student,
                f"پیام کلاس «{classroom.name}»",
                body,
                kind=Notification.Kind.SYSTEM,
                url=reverse("classes:detail", args=[classroom.pk]),
            )
            sent += 1
        messages.success(
            request,
            f"پیام برای {sent} عضو کلاس فرستاده شد." if sent else "این کلاس هنوز عضوی ندارد.",
        )
        return redirect("classes:detail", pk=classroom.pk)
