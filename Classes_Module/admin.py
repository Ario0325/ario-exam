from django.contrib import admin

from .models import Classroom, Membership


@admin.register(Classroom)
class ClassroomAdmin(admin.ModelAdmin):
    list_display = ("name", "code", "teacher", "is_archived", "created_at")
    search_fields = ("name", "code", "teacher__full_name", "teacher__email")
    list_filter = ("is_archived",)


@admin.register(Membership)
class MembershipAdmin(admin.ModelAdmin):
    list_display = ("classroom", "student", "joined_at")
    search_fields = ("classroom__name", "student__full_name", "student__email")
