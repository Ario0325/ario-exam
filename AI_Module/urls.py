from django.urls import path

from . import views

app_name = "ai"

urlpatterns = [
    path("teacher/ai/", views.AIStudioView.as_view(), name="studio"),
    path("teacher/ai/generate/", views.AIGenerateView.as_view(), name="generate"),
    path("teacher/ai/create/", views.AICreateExamView.as_view(), name="create"),
]
