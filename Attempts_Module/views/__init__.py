"""Attempt views package, grouped by workflow.

The former single ``views.py`` module is split into focused submodules while
this package keeps its public surface stable (``from . import views`` and
``views.<View>`` keep working):

- ``dashboard``: student dashboard
- ``runner``: exam runner, autosave, uploads, submit, integrity events
- ``results``: results, report card, certificate, public verification
- ``practice``: mistake-practice sessions
- ``common``: helpers and metadata shared across the views
"""

from .common import (
    TYPE_META,
    TYPE_TONE,
    _answer_flags,
    _answer_text,
    _attempt_for_user,
    _build_review,
    _correct_text,
    _option_map,
    _performance_row,
    _question_view,
    _topic_stats,
    _type_stats,
    normalize_cert_code,
)
from .dashboard import StudentDashboardView
from .practice import (
    PRACTICE_TYPES,
    PracticeCheckView,
    PracticeStartView,
    PracticeView,
    _practicable,
    _practice_orders,
)
from .results import (
    RESULTS_PAGE_SIZE,
    CertificateView,
    ReportCardView,
    ResultsListView,
    ResultView,
    VerifyView,
)
from .runner import (
    IMAGE_EXTS,
    INTEGRITY_DEBOUNCE_SECONDS,
    INTEGRITY_MAX_EVENTS,
    MAX_UPLOAD_MB,
    AnswerFileView,
    AutosaveView,
    IntegrityEventView,
    SubmitAttemptView,
    TakeExamView,
    _is_valid_image,
    _safe_name,
    _upload_limit,
)

__all__ = [
    "AnswerFileView",
    "AutosaveView",
    "CertificateView",
    "IMAGE_EXTS",
    "INTEGRITY_DEBOUNCE_SECONDS",
    "INTEGRITY_MAX_EVENTS",
    "IntegrityEventView",
    "MAX_UPLOAD_MB",
    "PRACTICE_TYPES",
    "PracticeCheckView",
    "PracticeStartView",
    "PracticeView",
    "RESULTS_PAGE_SIZE",
    "ReportCardView",
    "ResultView",
    "ResultsListView",
    "StudentDashboardView",
    "SubmitAttemptView",
    "TYPE_META",
    "TYPE_TONE",
    "TakeExamView",
    "VerifyView",
    "_answer_flags",
    "_answer_text",
    "_attempt_for_user",
    "_build_review",
    "_correct_text",
    "_is_valid_image",
    "_option_map",
    "_performance_row",
    "_practicable",
    "_practice_orders",
    "_question_view",
    "_safe_name",
    "_topic_stats",
    "_type_stats",
    "_upload_limit",
    "normalize_cert_code",
]
