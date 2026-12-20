from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied


class RoleRequiredMixin(LoginRequiredMixin):
    allowed_roles = ()

    def dispatch(self, request, *args, **kwargs):
        if (
            request.user.is_authenticated
            and self.allowed_roles
            and request.user.role not in self.allowed_roles
        ):
            raise PermissionDenied("شما به این بخش دسترسی ندارید.")
        return super().dispatch(request, *args, **kwargs)


class TeacherRequiredMixin(RoleRequiredMixin):
    allowed_roles = ("teacher",)


class StudentRequiredMixin(RoleRequiredMixin):
    allowed_roles = ("student",)
