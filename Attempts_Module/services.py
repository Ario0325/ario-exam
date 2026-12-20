import random
from contextlib import contextmanager
from datetime import timedelta
from decimal import Decimal
from typing import NamedTuple

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError, connection, transaction
from django.db.models import F, Max
from django.urls import reverse
from django.utils import timezone

from Core_Module.templatetags.ario import fa_digits
from Exams_Module.models import Exam
from Notifications_Module.models import Notification
from Notifications_Module.services import notify
from Questions_Module.grading import grade_question, is_empty_response

from .models import Answer, Attempt, Certificate

NUMBERING_RETRIES = 3


class SaveResult(NamedTuple):
    saved: int
    revision: int
    stale: bool = False


def _row_locks_supported():
    """True on backends that honour ``SELECT ... FOR UPDATE`` (PostgreSQL)."""
    return connection.features.has_select_for_update


def _lock_attempt(attempt):
    """Lock the attempt row and refresh ``attempt`` in place.

    PostgreSQL takes a real row lock. SQLite ignores ``select_for_update()``,
    so we touch a column first to take its database-wide write lock, then
    re-read the row under that lock.
    """
    if _row_locks_supported():
        locked = Attempt.objects.select_for_update().get(pk=attempt.pk)
        attempt.__dict__.update(locked.__dict__)
    else:
        Attempt.objects.filter(pk=attempt.pk).update(updated_at=F("updated_at"))
        attempt.refresh_from_db()


def _is_answered(question, answer):
    if answer is None:
        return False
    return bool(answer.file) or not is_empty_response(answer.response)


def _create_attempt(exam, student, deadline, question_ids, option_orders):
    """Create the attempt row with a collision-safe attempt number.

    ``count() + 1`` silently collides with the ``(exam, student, attempt_no)``
    unique constraint when two requests start together, which surfaces as a
    500. Re-reading ``Max`` inside a savepoint turns that collision into a retry.
    """
    last_error = None
    for _ in range(NUMBERING_RETRIES):
        highest = Attempt.objects.filter(exam=exam, student=student).aggregate(
            highest=Max("attempt_no")
        )["highest"]
        try:
            with transaction.atomic():
                attempt = Attempt.objects.create(
                    exam=exam,
                    student=student,
                    attempt_no=(highest or 0) + 1,
                    deadline_at=deadline,
                    max_score=Decimal(str(exam.total_points)),
                    question_order=question_ids,
                    option_orders=option_orders,
                )
                return attempt, True
        except IntegrityError as error:
            existing = Attempt.objects.filter(
                exam=exam, student=student, status=Attempt.Status.IN_PROGRESS
            ).first()
            if existing is not None:
                return existing, False
            last_error = error
    raise ValidationError(
        "شماره‌ی تلاش این آزمون هم‌زمان ساخته نشد؛ کمی بعد دوباره تلاش کنید."
    ) from last_error


def _question_ids(exam):
    return list(exam.questions.order_by("position", "id").values_list("id", flat=True))


def _build_layout(exam, question_ids):
    if exam.shuffle_questions:
        random.shuffle(question_ids)
    option_orders = {}
    if exam.shuffle_options:
        for question in exam.questions.filter(id__in=question_ids):
            if question.type in {"single", "multi"}:
                ids = [option["id"] for option in question.payload.get("options", [])]
                random.shuffle(ids)
                option_orders[str(question.id)] = ids
            elif question.type == "matching":
                ids = [item["id"] for item in question.payload.get("right", [])]
                random.shuffle(ids)
                option_orders[f"m{question.id}"] = ids
            elif question.type == "ordering":
                ids = [item["id"] for item in question.payload.get("items", [])]
                random.shuffle(ids)
                option_orders[f"i{question.id}"] = ids
    else:
        for question in exam.questions.filter(type="ordering"):
            ids = [item["id"] for item in question.payload.get("items", [])]
            random.shuffle(ids)
            option_orders[f"i{question.id}"] = ids
    return question_ids, option_orders


@transaction.atomic
def start_attempt(student, exam):
    if not exam.is_open:
        raise ValidationError("این آزمون در حال حاضر برای شرکت باز نیست.")
    with transaction.atomic():
        if _row_locks_supported():
            # Lock only this student's row: concurrent starts by the same
            # student serialize, different students never contend on one row.
            # ``student`` can be a SimpleLazyObject (request.user), so resolve
            # the model instead of calling type(student).objects.
            get_user_model().objects.select_for_update().get(pk=student.pk)
        else:
            # SQLite ignores SELECT ... FOR UPDATE; taking the write lock up
            # front keeps two concurrent starts from failing on a read->write
            # upgrade. PostgreSQL never reaches this branch, so opening the
            # exam page is a pure read there.
            Exam.objects.filter(pk=exam.pk).update(updated_at=F("updated_at"))
        attempt, created = _start_locked(student, exam)
    if created:
        notify(
            exam.teacher,
            f"شرکت تازه در «{exam.title}»",
            f"{student.full_name or student.email} آزمون را آغاز کرد.",
            kind=Notification.Kind.EXAM,
            url=reverse("exams:manage", kwargs={"slug": exam.slug}),
        )
    return attempt


def _start_locked(student, exam):
    active = (
        Attempt.objects.filter(
            exam=exam, student=student, status=Attempt.Status.IN_PROGRESS
        )
        .order_by("-started_at")
        .first()
    )
    if active:
        if timezone.now() <= active.deadline_at:
            return active, False
        active.status = Attempt.Status.EXPIRED
        active.submitted_at = timezone.now()
        active.save(update_fields=["status", "submitted_at", "updated_at"])

    used = Attempt.objects.filter(exam=exam, student=student).count()
    limit = exam.attempts_limit_for(student)
    if limit is not None and used >= limit:
        raise ValidationError("سقف تعداد شرکت در این آزمون تکمیل شده است.")

    question_ids = _question_ids(exam)
    if not question_ids:
        raise ValidationError("این آزمون هنوز سؤالی ندارد.")
    question_ids, option_orders = _build_layout(exam, question_ids)

    deadline = timezone.now() + timezone.timedelta(minutes=exam.duration_minutes)
    if exam.ends_at and exam.ends_at < deadline:
        deadline = exam.ends_at

    return _create_attempt(exam, student, deadline, question_ids, option_orders)


def ordered_questions(attempt):
    ids = attempt.question_order or _question_ids(attempt.exam)
    questions = {question.id: question for question in attempt.exam.questions.all()}
    return [questions[question_id] for question_id in ids if question_id in questions]


def ensure_attempt_writable(attempt):
    if not attempt.is_in_progress:
        raise ValidationError("این تلاش بسته شده است.")
    if timezone.now() > attempt.deadline_at:
        attempt.status = Attempt.Status.EXPIRED
        attempt.submitted_at = timezone.now()
        attempt.save(update_fields=["status", "submitted_at", "updated_at"])
        raise ValidationError("زمان آزمون به پایان رسیده است.")


@contextmanager
def attempt_transaction(attempt, *, allow_closed=False):
    error = None
    with transaction.atomic():
        _lock_attempt(attempt)
        if not allow_closed or attempt.is_in_progress:
            try:
                ensure_attempt_writable(attempt)
            except ValidationError as caught:
                error = caught
        if error is None:
            yield attempt
    if error is not None:
        raise error


def save_answers(attempt, answers, flags=None, client_seq=None):
    with attempt_transaction(attempt):
        return _save_answers(attempt, answers, flags, client_seq)


def _save_answers(attempt, answers, flags, client_seq=None):
    """Upsert only the answers and flags present in the payload.

    ``answers`` may be a delta (only changed questions) or a full snapshot;
    both are handled as upserts in two statements (one insert, one update).
    ``client_seq`` is an optional ordering/idempotency token: a replay or an
    older request from another tab is acknowledged without touching the row.
    """
    if client_seq is not None and client_seq <= attempt.last_client_seq:
        return SaveResult(0, attempt.revision, True)

    if not isinstance(answers, dict) or (flags is not None and not isinstance(flags, dict)):
        raise ValidationError("داده‌ی نامعتبر.")

    valid_ids = {question.id for question in ordered_questions(attempt)}
    flags = flags or {}

    responses = {}
    for raw_id, response in (answers or {}).items():
        try:
            question_id = int(raw_id)
        except (TypeError, ValueError):
            continue
        if question_id not in valid_ids:
            continue
        responses[question_id] = response if response is not None else {}

    flag_updates = {}
    for raw_id, value in flags.items():
        try:
            question_id = int(raw_id)
        except (TypeError, ValueError):
            continue
        if question_id in valid_ids:
            flag_updates[question_id] = bool(value)

    touched_ids = set(responses) | set(flag_updates)
    existing = (
        {
            answer.question_id: answer
            for answer in Answer.objects.filter(
                attempt=attempt, question_id__in=touched_ids
            )
        }
        if touched_ids
        else {}
    )

    now = timezone.now()
    to_create, to_update = [], []
    for question_id in touched_ids:
        answer = existing.get(question_id)
        if answer is None:
            to_create.append(
                Answer(
                    attempt=attempt,
                    question_id=question_id,
                    response=responses.get(question_id, {}),
                    flagged=flag_updates.get(question_id, False),
                    updated_at=now,
                )
            )
            continue
        if question_id in responses:
            answer.response = responses[question_id]
        if question_id in flag_updates:
            answer.flagged = flag_updates[question_id]
        answer.updated_at = now
        to_update.append(answer)

    # bulk_* bypass auto_now, so updated_at is set explicitly above.
    if to_create:
        Answer.objects.bulk_create(to_create)
    if to_update:
        Answer.objects.bulk_update(to_update, ["response", "flagged", "updated_at"])

    saved = len(to_create) + len(to_update)
    update_fields = []
    if saved:
        attempt.revision += 1
        update_fields.append("revision")
    if client_seq is not None:
        attempt.last_client_seq = int(client_seq)
        update_fields.append("last_client_seq")
    if update_fields:
        update_fields.append("updated_at")
        attempt.save(update_fields=update_fields)
    return SaveResult(saved, attempt.revision, False)


def submit_attempt(attempt):
    with attempt_transaction(attempt, allow_closed=True):
        return _submit_attempt(attempt)


def _submit_attempt(attempt):
    if attempt.status in {Attempt.Status.SUBMITTED, Attempt.Status.GRADED}:
        return attempt
    if attempt.status == Attempt.Status.EXPIRED:
        raise ValidationError("زمان آزمون به پایان رسیده است.")

    questions = ordered_questions(attempt)
    answers_by_question = {
        answer.question_id: answer for answer in attempt.answers.all()
    }

    if attempt.exam.require_all:
        answered = sum(
            1
            for question in questions
            if _is_answered(question, answers_by_question.get(question.id))
        )
        missing = len(questions) - answered
        if missing:
            raise ValidationError(
                f"به همه‌ی سؤال‌ها پاسخ نداده‌اید؛ {fa_digits(missing)} سؤال بی‌پاسخ است."
            )

    total = Decimal("0")
    needs_review = False
    penalty = Decimal(str(attempt.exam.wrong_penalty or 0)) / Decimal("100")
    now = timezone.now()
    to_create, to_update = [], []

    for question in questions:
        answer = answers_by_question.get(question.id)
        response = answer.response if answer is not None else {}
        is_correct, points = grade_question(question, response)
        if is_correct is None:
            needs_review = True
            if answer is None:
                # A question never opened still has to reach the teacher's queue.
                to_create.append(
                    Answer(attempt=attempt, question=question, updated_at=now)
                )
                continue
            answer.is_correct = None
            answer.awarded_points = None
            answer.graded_by = ""
        elif answer is not None:
            awarded = Decimal(str(points or 0))
            if (
                not is_correct
                and awarded == 0
                and penalty > 0
                and not is_empty_response(response)
            ):
                # Negative marking: a wrong (but attempted) answer costs a share
                # of the question's points; the total is floored at zero below.
                awarded = -(Decimal(str(question.points)) * penalty).quantize(
                    Decimal("0.01")
                )
            answer.is_correct = bool(is_correct)
            answer.awarded_points = awarded
            answer.graded_by = Answer.GradedBy.AUTO
            total += awarded
        else:
            continue
        answer.updated_at = now
        to_update.append(answer)

    # bulk_* bypass auto_now, so updated_at is set explicitly above.
    if to_create:
        Answer.objects.bulk_create(to_create)
    if to_update:
        Answer.objects.bulk_update(
            to_update, ["is_correct", "awarded_points", "graded_by", "updated_at"]
        )

    attempt.score = max(Decimal("0"), min(total, attempt.max_score))
    attempt.needs_review = needs_review
    attempt.status = Attempt.Status.SUBMITTED if needs_review else Attempt.Status.GRADED
    attempt.submitted_at = timezone.now()
    attempt.save(
        update_fields=[
            "score",
            "needs_review",
            "status",
            "submitted_at",
            "updated_at",
        ]
    )

    result_url = reverse("attempts:result", kwargs={"pk": attempt.pk})
    notify(
        attempt.student,
        "کارنامه‌ی آزمون آماده شد",
        f"نتیجه‌ی «{attempt.exam.title}» ثبت شد.",
        kind=Notification.Kind.RESULT,
        url=result_url,
    )
    notify(
        attempt.exam.teacher,
        "پاسخ تازه ثبت شد",
        f"{attempt.student.full_name or attempt.student.email} آزمون «{attempt.exam.title}» را ارسال کرد.",
        kind=Notification.Kind.EXAM,
        url=reverse("exams:manage", kwargs={"slug": attempt.exam.slug}),
    )
    return attempt


def manual_grade(answer, awarded_points, feedback=""):
    with attempt_transaction(answer.attempt, allow_closed=True) as attempt:
        if attempt.status not in {Attempt.Status.SUBMITTED, Attempt.Status.GRADED}:
            raise ValidationError("فقط پاسخ‌های ارسال‌شده قابل تصحیح هستند.")
        answer.refresh_from_db()
        answer.attempt = attempt
        return _manual_grade(answer, awarded_points, feedback)


def _recalculate_attempt(attempt):
    """Recompute score/review state after any grade change and sync the certificate."""
    attempt.score = max(
        Decimal("0"),
        min(
            sum((item.awarded_points or Decimal("0")) for item in attempt.answers.all()),
            attempt.max_score,
        ),
    )
    attempt.needs_review = attempt.answers.filter(
        awarded_points__isnull=True
    ).exists()
    attempt.status = Attempt.Status.SUBMITTED if attempt.needs_review else Attempt.Status.GRADED
    attempt.save(update_fields=["score", "needs_review", "status", "updated_at"])
    if not attempt.passed:
        # A regrade that drops the score below the threshold revokes the certificate.
        Certificate.objects.filter(attempt=attempt).delete()


def _manual_grade(answer, awarded_points, feedback):
    answer.awarded_points = Decimal(str(awarded_points))
    answer.is_correct = answer.awarded_points >= Decimal(str(answer.question.points))
    answer.feedback = feedback
    answer.graded_by = Answer.GradedBy.TEACHER
    answer.ai_confidence = None
    answer.save(
        update_fields=[
            "awarded_points",
            "is_correct",
            "feedback",
            "graded_by",
            "ai_confidence",
            "updated_at",
        ]
    )

    attempt = answer.attempt
    _recalculate_attempt(attempt)
    body = f"معلم به سؤال «{answer.question.stem[:60]}» نمره‌ی {fa_digits(awarded_points)} داد."
    if feedback:
        body += f" بازخورد: {feedback[:140]}"
    notify(
        attempt.student,
        "نمره‌ی دستی آزمون ثبت شد",
        body,
        kind=Notification.Kind.RESULT,
        url=reverse("attempts:result", kwargs={"pk": attempt.pk}),
    )
    return attempt


def apply_ai_grades(attempt, grades, *, notify_student=True):
    """Apply AI grades to pending answers of one submitted attempt.

    ``grades`` is a list of ``{"answer_id", "points", "feedback", "confidence"}``
    rows. Only answers that are still pending (``awarded_points`` is NULL) are
    touched, so a teacher's manual grade or a concurrent request is never
    overwritten. The whole batch is one transaction and produces at most one
    notification for the student. Returns ``(attempt, applied_count)``.
    """
    with attempt_transaction(attempt, allow_closed=True) as locked:
        if locked.status not in {Attempt.Status.SUBMITTED, Attempt.Status.GRADED}:
            raise ValidationError("فقط پاسخ‌های ارسال‌شده قابل تصحیح هستند.")
        answers = {
            answer.pk: answer
            for answer in locked.answers.select_related("question")
        }
        now = timezone.now()
        applied = 0
        for row in grades or []:
            if not isinstance(row, dict):
                continue
            answer = answers.get(row.get("answer_id"))
            if answer is None or answer.awarded_points is not None:
                continue
            try:
                points = Decimal(str(row.get("points", 0)))
            except (ArithmeticError, TypeError, ValueError):
                continue
            if not points.is_finite():
                continue
            max_points = Decimal(str(answer.question.points))
            points = max(Decimal("0"), min(max_points, points))
            answer.awarded_points = points
            answer.is_correct = points >= max_points
            answer.feedback = str(row.get("feedback") or "")[:1000]
            answer.graded_by = Answer.GradedBy.AI
            confidence = row.get("confidence")
            answer.ai_confidence = (
                int(confidence)
                if isinstance(confidence, int) and not isinstance(confidence, bool) and 0 <= confidence <= 100
                else None
            )
            answer.updated_at = now
            answer.save(
                update_fields=[
                    "awarded_points",
                    "is_correct",
                    "feedback",
                    "graded_by",
                    "ai_confidence",
                    "updated_at",
                ]
            )
            applied += 1
        if not applied:
            return locked, 0
        _recalculate_attempt(locked)
        if notify_student:
            notify(
                locked.student,
                "تصحیح پاسخ‌ها با هوش مصنوعی انجام شد",
                f"پاسخ‌های تشریحی تو در «{locked.exam.title}» تصحیح شد؛ نمره و بازخورد را در کارنامه ببین.",
                kind=Notification.Kind.RESULT,
                url=reverse("attempts:result", kwargs={"pk": locked.pk}),
            )
        return locked, applied


def grant_extra_attempt(exam, student, teacher, note=""):
    """Give one student an extra attempt beyond ``attempts_allowed``."""
    from Exams_Module.models import ExtraAttemptGrant

    grant, created = ExtraAttemptGrant.objects.get_or_create(
        exam=exam,
        student=student,
        defaults={"extra_attempts": 1, "note": note[:200], "granted_by": teacher},
    )
    if not created:
        grant.extra_attempts += 1
        grant.note = note[:200] or grant.note
        grant.granted_by = teacher
        grant.save(update_fields=["extra_attempts", "note", "granted_by", "updated_at"])
    body = "معلم یک فرصت شرکت اضافه برای تو در نظر گرفت."
    if exam.is_private and exam.access_code:
        body += f" کد ورود آزمون: {exam.access_code}"
    notify(
        student,
        f"فرصت مجدد برای «{exam.title}»",
        body,
        kind=Notification.Kind.EXAM,
        url=reverse("exams:detail", kwargs={"slug": exam.slug}),
    )
    return grant


def extend_attempt_deadline(attempt, minutes):
    """Push the deadline of an in-progress attempt forward and tell the student."""
    if not attempt.is_in_progress:
        raise ValidationError("فقط تلاش در حال انجام را می‌توان تمدید کرد.")
    if minutes < 1 or minutes > 240:
        raise ValidationError("مدت تمدید باید بین ۱ تا ۲۴۰ دقیقه باشد.")
    base = max(attempt.deadline_at, timezone.now())
    attempt.deadline_at = base + timezone.timedelta(minutes=minutes)
    attempt.save(update_fields=["deadline_at", "updated_at"])
    notify(
        attempt.student,
        f"مهلت آزمون «{attempt.exam.title}» تمدید شد",
        f"{fa_digits(minutes)} دقیقه به مهلت پاسخ‌گویی تو اضافه شد؛ با خیال راحت ادامه بده.",
        kind=Notification.Kind.EXAM,
        url=reverse("attempts:take", kwargs={"slug": attempt.exam.slug}),
    )
    return attempt


def expire_overdue_attempts(exam=None, now=None, grace=timedelta(hours=24)):
    """Mark overdue in-progress attempts as expired in one statement.

    The grace window is deliberate: a teacher can still rescue a student whose
    connection dropped at the deadline by extending the attempt. Only attempts
    overdue beyond the grace period are swept. Run from the ``expire_attempts``
    management command (or a scheduler) — no worker is required locally.
    """
    now = now or timezone.now()
    cutoff = now - grace
    queryset = Attempt.objects.filter(
        status=Attempt.Status.IN_PROGRESS, deadline_at__lt=cutoff
    )
    if exam is not None:
        queryset = queryset.filter(exam=exam)
    return queryset.update(
        status=Attempt.Status.EXPIRED, submitted_at=now, updated_at=now
    )
