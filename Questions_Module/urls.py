from django.urls import path

from . import views

app_name = "questions"

urlpatterns = [
    path("teacher/questions/", views.QuestionBankView.as_view(), name="bank"),
    path(
        "teacher/questions/save/",
        views.TemplateSaveView.as_view(),
        name="template_save",
    ),
    path(
        "teacher/questions/<int:pk>/delete/",
        views.TemplateDeleteView.as_view(),
        name="template_delete",
    ),
    path(
        "teacher/questions/picker/",
        views.TemplatePickerView.as_view(),
        name="picker",
    ),
    path(
        "teacher/questions/import/",
        views.TemplateImportView.as_view(),
        name="template_import",
    ),
    path(
        "teacher/questions/csv/template/",
        views.QuestionCSVTemplateView.as_view(),
        name="csv_template",
    ),
    path(
        "teacher/questions/csv/import/",
        views.QuestionCSVImportView.as_view(),
        name="csv_import",
    ),
]
