"""SQL-level aggregates for the exam management page (kept out of the view)."""

from Attempts_Module.models import Answer, Attempt


def answer_aggregates(exam):
    """Return ``(answered_by_attempt, stats_by_question)`` for finished attempts.

    Only five light columns are streamed instead of instantiating every
    Answer row: the 2000-attempt benchmark exam has 40k answers and building
    the full ORM objects used to cost ~5s CPU per manage-page view.
    """
    answered_by_attempt = {}
    stats_by_question = {}
    rows = (
        Answer.objects.filter(attempt__exam=exam)
        .exclude(attempt__status=Attempt.Status.IN_PROGRESS)
        .values_list("attempt_id", "question_id", "response", "file", "is_correct")
    )
    for attempt_id, question_id, response, file_name, is_correct in rows:
        answered = response not in (None, {}, []) or bool(file_name)
        if answered:
            answered_by_attempt[attempt_id] = (
                answered_by_attempt.get(attempt_id, 0) + 1
            )
        stats = stats_by_question.setdefault(
            question_id, {"answered": 0, "correct": 0, "pending": 0}
        )
        if is_correct is True:
            stats["correct"] += 1
        elif is_correct is None:
            stats["pending"] += 1
        if answered:
            stats["answered"] += 1
    return answered_by_attempt, stats_by_question
