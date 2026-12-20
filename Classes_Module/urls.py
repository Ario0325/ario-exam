from django.urls import path

from . import views

app_name = "classes"

urlpatterns = [
    path("teacher/classes/", views.TeacherClassListView.as_view(), name="teacher_list"),
    path("teacher/classes/create/", views.ClassCreateView.as_view(), name="create"),
    path("classes/join/", views.ClassJoinView.as_view(), name="join"),
    path("classes/<int:pk>/", views.ClassDetailView.as_view(), name="detail"),
    path("classes/<int:pk>/archive/", views.ClassArchiveView.as_view(), name="archive"),
    path(
        "classes/<int:pk>/members/<int:student_id>/remove/",
        views.ClassRemoveMemberView.as_view(),
        name="remove_member",
    ),
    path(
        "classes/<int:pk>/exams/assign/",
        views.ClassAssignExamView.as_view(),
        name="assign_exam",
    ),
    path(
        "classes/<int:pk>/exams/<int:exam_id>/remove/",
        views.ClassUnassignExamView.as_view(),
        name="unassign_exam",
    ),
    path("classes/<int:pk>/announce/", views.ClassAnnounceView.as_view(), name="announce"),
]
