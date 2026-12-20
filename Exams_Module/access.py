"""Who may open an exam: the owner, a code-holder, or a class member."""

from Classes_Module.models import Membership


def access_session_key(exam):
    return f"exam_access_{exam.pk}"


def is_staff_viewer(user, exam):
    """The exam's own teacher (or a superuser) never meets the gate."""
    if not getattr(user, "is_authenticated", False):
        return False
    if user.is_superuser:
        return True
    return user.is_teacher and exam.teacher_id == user.pk


def is_class_member(user, exam):
    if not getattr(user, "is_authenticated", False) or not user.is_student:
        return False
    return Membership.objects.filter(
        student=user, classroom__in=exam.classrooms.all()
    ).exists()


def has_class_access(user, exam):
    if not exam.is_class_only:
        return True
    if is_staff_viewer(user, exam):
        return True
    return is_class_member(user, exam)


def exam_access(request, exam):
    """Return ``(allowed, reason)`` where reason is ``"code"`` or ``"class"``."""
    if is_staff_viewer(request.user, exam):
        return True, ""
    if exam.is_private and not request.session.get(access_session_key(exam)):
        return False, "code"
    if exam.is_class_only and not is_class_member(request.user, exam):
        return False, "class"
    return True, ""


def grant_code_access(request, exam):
    request.session[access_session_key(exam)] = True
    request.session.modified = True
