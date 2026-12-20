"""Teacher-facing exam views package, grouped by workflow.

The former single ``views_teacher.py`` module is split into focused submodules
while this package keeps its public surface stable (``views_teacher.<View>``):

- ``dashboard``: teacher dashboard
- ``builder``: exam builder, draft autosave, publish, duplicate, archive, delete
- ``exam_manage``: results, CSV export, live monitoring, print, grading,
  extra attempts, deadline extension and class assignment
- ``common``: helpers and constants shared across the views
"""

from .ai_grading import ExamAIGradeView, ai_review_context
from .builder import (
    ArchiveExamView,
    BuilderEditView,
    BuilderNewView,
    DeleteExamView,
    DraftSaveView,
    DuplicateExamView,
    PublishExamView,
    RestoreExamView,
)
from .common import (
    PERSIAN_DIGITS_TO_LATIN,
    PUBLISH_AUDIENCE_LIMIT,
    RESULTS_PAGE_SIZE,
    REVIEW_PAGE_SIZE,
    UNTITLED_STEM,
    _answer_text,
    _as_int,
    _axis_date,
    _clean_access_code,
    _exam_payload,
    _jalali_clock,
    _jalali_text,
    _owned_exam,
    _parse_jalali,
    _pass_percent_from_settings,
    _plain_decimal,
    _planned_questions,
    _question_signature,
    _redirect_back,
    _signature,
)
from .dashboard import TeacherDashboardView
from .exam_manage import (
    ExamClassAssignView,
    ExamClassRemoveView,
    ExamLiveView,
    ExamManageView,
    ExamPrintView,
    ExamResultsCSVView,
    ExtendAttemptView,
    GrantExtraAttemptView,
    ManualGradeView,
)

__all__ = [
    "ArchiveExamView",
    "BuilderEditView",
    "BuilderNewView",
    "DeleteExamView",
    "DraftSaveView",
    "DuplicateExamView",
    "ExamAIGradeView",
    "ExamClassAssignView",
    "ExamClassRemoveView",
    "ExamLiveView",
    "ExamManageView",
    "ExamPrintView",
    "ExamResultsCSVView",
    "ExtendAttemptView",
    "GrantExtraAttemptView",
    "ManualGradeView",
    "PERSIAN_DIGITS_TO_LATIN",
    "PUBLISH_AUDIENCE_LIMIT",
    "PublishExamView",
    "RESULTS_PAGE_SIZE",
    "REVIEW_PAGE_SIZE",
    "RestoreExamView",
    "TeacherDashboardView",
    "UNTITLED_STEM",
    "ai_review_context",
    "_answer_text",
    "_as_int",
    "_axis_date",
    "_clean_access_code",
    "_exam_payload",
    "_jalali_clock",
    "_jalali_text",
    "_owned_exam",
    "_parse_jalali",
    "_pass_percent_from_settings",
    "_plain_decimal",
    "_planned_questions",
    "_question_signature",
    "_redirect_back",
    "_signature",
]
