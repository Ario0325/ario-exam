from django.urls import path

from . import views

app_name = "attempts"

urlpatterns = [
    path("dashboard/", views.StudentDashboardView.as_view(), name="student_dashboard"),
    path("exams/<str:slug>/take/", views.TakeExamView.as_view(), name="take"),
    path("attempts/<uuid:pk>/autosave/", views.AutosaveView.as_view(), name="autosave"),
    path("attempts/<uuid:pk>/submit/", views.SubmitAttemptView.as_view(), name="submit"),
    path(
        "attempts/<uuid:pk>/integrity/",
        views.IntegrityEventView.as_view(),
        name="integrity",
    ),
    path(
        "attempts/<uuid:attempt>/answer/<int:answer_id>/file/",
        views.AnswerFileView.as_view(),
        name="file",
    ),
    path("results/", views.ResultsListView.as_view(), name="my_results"),
    path("results/<uuid:pk>/", views.ResultView.as_view(), name="result"),
    path("results/<uuid:pk>/report/", views.ReportCardView.as_view(), name="report"),
    path(
        "results/<uuid:pk>/certificate/",
        views.CertificateView.as_view(),
        name="certificate",
    ),
    path(
        "results/<uuid:pk>/practice/",
        views.PracticeStartView.as_view(),
        name="practice_start",
    ),
    path("practice/<uuid:pk>/", views.PracticeView.as_view(), name="practice"),
    path(
        "practice/<uuid:pk>/check/",
        views.PracticeCheckView.as_view(),
        name="practice_check",
    ),
    path("verify/", views.VerifyView.as_view(), name="verify"),
    path("verify/<str:code>/", views.VerifyView.as_view(), name="verify_code"),
]
