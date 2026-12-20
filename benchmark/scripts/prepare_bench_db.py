"""Build an isolated benchmark database with realistic, high-volume data.

Run with the project's Python 3.14:

    python benchmark/scripts/prepare_bench_db.py

It copies the real ``db.sqlite3`` to ``benchmark/bench.sqlite3`` (never edits
the original), then adds:

* one benchmark teacher + 2000 benchmark students (shared password hash),
* one published 10-question exam (``benchmark-exam-2000``) with 2000
  in-progress attempts (for exam-runner / autosave load),
* 2000 graded attempts on the existing 20-question exam (for results pages),
* 2000 student sessions + teacher/demo sessions, written to
  ``benchmark/data/seed_manifest.json`` for the load generator.
"""

import json
import os
import shutil
import sys
import time
from datetime import timedelta
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parents[2]
BENCH_DIR = PROJECT_DIR / "benchmark"
sys.path.insert(0, str(PROJECT_DIR))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "benchmark.bench_settings")

import django  # noqa: E402

django.setup()

from django.contrib.auth import BACKEND_SESSION_KEY, HASH_SESSION_KEY, SESSION_KEY  # noqa: E402
from django.contrib.auth.hashers import make_password  # noqa: E402
from django.contrib.sessions.backends.db import SessionStore  # noqa: E402
from django.db import transaction  # noqa: E402
from django.utils import timezone  # noqa: E402

from Accounts_Module.models import User  # noqa: E402
from Attempts_Module.models import Answer, Attempt  # noqa: E402
from Exams_Module.models import Exam  # noqa: E402
from Questions_Module.models import Question  # noqa: E402

N_STUDENTS = 2000
BENCH_PASSWORD = "BenchPass1404!"
BENCH_EXAM_SLUG = "benchmark-exam-2000"
FULL_EXAM_SLUG = "benchmark-exam-full"
RESULTS_EXAM_ID = 9  # existing 20-question exam with all 10 question types
BACKEND = "django.contrib.auth.backends.ModelBackend"


def copy_database():
    src = PROJECT_DIR / "db.sqlite3"
    dst = BENCH_DIR / "bench.sqlite3"
    if dst.exists():
        dst.unlink()
    shutil.copy2(src, dst)
    print(f"[db] copied {src.name} -> {dst} ({dst.stat().st_size / 1e6:.2f} MB)")


def make_session(user, days=7):
    session = SessionStore()
    session[SESSION_KEY] = str(user.pk)
    session[BACKEND_SESSION_KEY] = BACKEND
    session[HASH_SESSION_KEY] = user.get_session_auth_hash()
    session.set_expiry(60 * 60 * 24 * days)
    session.create()
    return session.session_key


def correct_response(question):
    key = question.answer_key or {}
    qtype = question.type
    if qtype == "single":
        return key.get("correct_id")
    if qtype == "multi":
        return list(key.get("correct_ids") or [])
    if qtype == "truefalse":
        return bool(key.get("value"))
    if qtype == "fill":
        return [options[0] for options in key.get("accepts", []) if options]
    if qtype == "numeric":
        return key.get("value")
    if qtype == "short":
        accepts = key.get("accepts") or []
        return accepts[0] if accepts else "پاسخ نمونه"
    if qtype == "matching":
        return list(key.get("right_ids") or [])
    if qtype == "ordering":
        return list(key.get("order") or [])
    if qtype == "essay":
        return "پاسخ تشریحی نمونه‌ی دانشجو برای آزمون بنچمارک."
    if qtype == "upload":
        return {"name": "answer.pdf"}
    return None


@transaction.atomic
def main():
    t0 = time.time()
    now = timezone.now()

    # --- clean previous benchmark rows (safe: only bench.* emails / bench exam)
    old_users = User.objects.filter(email__startswith="bench.")
    old_exam = Exam.objects.filter(slug__in=[BENCH_EXAM_SLUG, FULL_EXAM_SLUG])
    if old_exam.exists():
        old_exam.delete()
    if old_users.exists():
        old_users.delete()
    print(f"[clean] removed old bench data ({time.time() - t0:.1f}s)")

    # --- teacher + students
    shared_hash = make_password(BENCH_PASSWORD)
    teacher = User.objects.create(
        email="bench.teacher@ario.example",
        full_name="معلم بنچمارک",
        role=User.Role.TEACHER,
        major="مهندسی نرم‌افزار",
        city="تهران",
        is_active=True,
        password=shared_hash,
    )
    students = [
        User(
            email=f"bench.student.{i:04d}@ario.example",
            full_name=f"دانشجوی بنچمارک {i}",
            role=User.Role.STUDENT,
            student_code=f"99{i:05d}",
            major="مهندسی کامپیوتر",
            city="تهران",
            is_active=True,
            password=shared_hash,
        )
        for i in range(1, N_STUDENTS + 1)
    ]
    User.objects.bulk_create(students, batch_size=500)
    students = list(
        User.objects.filter(email__startswith="bench.student.").order_by("email")
    )
    print(f"[users] teacher + {len(students)} students ({time.time() - t0:.1f}s)")

    # --- benchmark exam: 10 single-choice questions
    exam = Exam.objects.create(
        teacher=teacher,
        title="آزمون بنچمارک ۲۰۰۰ کاربر همزمان",
        slug=BENCH_EXAM_SLUG,
        description="آزمون آزمایشی برای سنجش بار همزمان؛ ۱۰ سؤال تک‌گزینه‌ای.",
        subject=Exam.Subject.MATH,
        level=Exam.Level.INTERMEDIATE,
        duration_minutes=240,
        attempts_allowed=0,
        shuffle_questions=False,
        shuffle_options=False,
        show_answers=True,
        require_all=False,
        status=Exam.Status.PUBLISHED,
        published_at=now,
        pass_percent=50,
        wrong_penalty=0,
        integrity_monitor=False,
    )
    questions = []
    for idx in range(1, 11):
        questions.append(
            Question(
                exam=exam,
                type=Question.Type.SINGLE,
                stem=f"سؤال {idx}: حاصل عبارت {idx} × {idx + 1} کدام است؟",
                topic="ریاضی پایه",
                points=2,
                position=idx,
                payload={
                    "options": [
                        {"id": "o1", "text": str(idx * (idx + 1))},
                        {"id": "o2", "text": str(idx * (idx + 1) + 1)},
                        {"id": "o3", "text": str(idx + (idx + 1))},
                        {"id": "o4", "text": str(idx * idx)},
                    ]
                },
                answer_key={"correct_id": "o1"},
                explanation="حاصل ضرب دو عدد متوالی.",
            )
        )
    Question.objects.bulk_create(questions)
    questions = list(exam.questions.order_by("position"))
    qids = [q.id for q in questions]
    print(f"[exam] {exam.slug} with {len(questions)} questions ({time.time() - t0:.1f}s)")

    # --- 2000 in-progress attempts on the benchmark exam
    deadline = now + timedelta(hours=6)
    attempts = [
        Attempt(
            exam=exam,
            student=student,
            attempt_no=1,
            status=Attempt.Status.IN_PROGRESS,
            deadline_at=deadline,
            question_order=qids,
            option_orders={},
            score=0,
            max_score=20,
        )
        for student in students
    ]
    Attempt.objects.bulk_create(attempts, batch_size=500)
    print(f"[attempts] {len(attempts)} in-progress ({time.time() - t0:.1f}s)")

    # --- an open copy of the 20-question exam (all 10 question types) for the
    #     full exam-runner UI; the original exam #9 ended in November 2026
    results_exam = Exam.objects.get(pk=RESULTS_EXAM_ID)
    src_questions = list(results_exam.questions.order_by("position"))
    full_exam = Exam.objects.create(
        teacher=teacher,
        title="آزمون بنچمارک — همه‌ی انواع سؤال",
        slug=FULL_EXAM_SLUG,
        description="نسخه‌ی باز آزمون ۲۰ سؤالی با هر ۱۰ نوع سؤال برای بنچمارک رابط آزمون‌دهی.",
        subject=results_exam.subject,
        level=results_exam.level,
        duration_minutes=240,
        attempts_allowed=0,
        shuffle_questions=False,
        shuffle_options=False,
        show_answers=True,
        require_all=False,
        status=Exam.Status.PUBLISHED,
        published_at=now,
        pass_percent=50,
        wrong_penalty=0,
        integrity_monitor=False,
    )
    Question.objects.bulk_create(
        [
            Question(
                exam=full_exam, type=q.type, stem=q.stem, topic=q.topic, points=q.points,
                position=q.position, payload=q.payload, answer_key=q.answer_key,
                explanation=q.explanation,
            )
            for q in src_questions
        ]
    )
    full_questions = list(full_exam.questions.order_by("position"))
    full_total = sum(q.points for q in full_questions)
    full_attempt = Attempt.objects.create(
        exam=full_exam,
        student=students[1],
        attempt_no=1,
        status=Attempt.Status.IN_PROGRESS,
        deadline_at=now + timedelta(hours=6),
        question_order=[q.id for q in full_questions],
        option_orders={},
        score=0,
        max_score=full_total,
    )

    # --- 2000 graded attempts on the existing 20-question exam (results pages)
    res_questions = src_questions
    total_points = sum(q.points for q in res_questions)
    res_attempts = []
    for student in students:
        res_attempts.append(
            Attempt(
                exam=results_exam,
                student=student,
                attempt_no=1,
                status=Attempt.Status.GRADED,
                deadline_at=now + timedelta(hours=1),
                submitted_at=now - timedelta(hours=2),
                question_order=[q.id for q in res_questions],
                option_orders={},
                score=0,
                max_score=total_points,
                needs_review=False,
            )
        )
    Attempt.objects.bulk_create(res_attempts, batch_size=500)
    res_attempts = list(
        Attempt.objects.filter(exam=results_exam, student__email__startswith="bench.student.")
        .order_by("student__email")
    )
    answers = []
    manual_types = {"essay", "upload"}
    wrong_ids = {res_questions[-1].id, res_questions[-2].id} if len(res_questions) > 2 else set()
    score_by_attempt = {}
    for attempt in res_attempts:
        score = 0
        for q in res_questions:
            resp = correct_response(q)
            if q.type in manual_types:
                is_correct, awarded, graded_by = False, 0, Answer.GradedBy.TEACHER
            elif q.id in wrong_ids:
                is_correct, awarded, graded_by = False, 0, Answer.GradedBy.AUTO
            else:
                is_correct, awarded, graded_by = True, q.points, Answer.GradedBy.AUTO
                score += q.points
            answers.append(
                Answer(
                    attempt=attempt,
                    question=q,
                    response=resp if resp is not None else {},
                    is_correct=is_correct,
                    awarded_points=awarded,
                    graded_by=graded_by,
                    feedback="",
                    flagged=False,
                )
            )
        score_by_attempt[attempt.pk] = score
    Answer.objects.bulk_create(answers, batch_size=4000)
    # set scores with a single CASE-less loop over a small number of distinct values
    from django.db.models import Case, When, Value

    whens = [When(pk=pk, then=Value(score)) for pk, score in score_by_attempt.items()]
    Attempt.objects.filter(pk__in=score_by_attempt.keys()).update(score=Case(*whens))
    print(
        f"[results] {len(res_attempts)} graded attempts, {len(answers)} answers "
        f"({time.time() - t0:.1f}s)"
    )

    # --- sessions
    student_sessions = [make_session(s) for s in students]
    teacher_session = make_session(teacher)
    demo_teacher = User.objects.filter(email="azade.nouri@ario.example").first()
    demo_student = User.objects.filter(email="sara.rezaei@ario.example").first()
    demo_teacher_session = make_session(demo_teacher) if demo_teacher else None
    demo_student_session = make_session(demo_student) if demo_student else None

    # --- manifest for load generator & browser audit
    manifest = {
        "created_at": now.isoformat(),
        "bench_exam_slug": BENCH_EXAM_SLUG,
        "bench_exam_question_ids": qids,
        "full_exam_slug": FULL_EXAM_SLUG,
        "full_exam_question_ids": [q.id for q in full_questions],
        "results_exam_slug": results_exam.slug,
        "teacher": {
            "email": teacher.email,
            "password": BENCH_PASSWORD,
            "session": teacher_session,
            "exams": {
                BENCH_EXAM_SLUG: {"manage": f"/teacher/exams/{BENCH_EXAM_SLUG}/manage/"},
                results_exam.slug: {"manage": f"/teacher/exams/{results_exam.slug}/manage/"},
            },
        },
        "students": [
            {
                "email": s.email,
                "session": student_sessions[i],
                "bench_attempt": str(attempts[i].pk),
                "result_attempt": str(res_attempts[i].pk),
                "full_attempt": str(full_attempt.pk) if i == 1 else None,
            }
            for i, s in enumerate(students)
        ],
        "demo": {
            "teacher_email": demo_teacher.email if demo_teacher else None,
            "teacher_session": demo_teacher_session,
            "student_email": demo_student.email if demo_student else None,
            "student_session": demo_student_session,
            "student_password": "ArioDemo1404!",
        },
    }
    out = Path(os.environ.get("BENCH_MANIFEST_OUT", BENCH_DIR / "data" / "seed_manifest.json"))
    out.write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
    db_note = ""
    try:
        db_note = f" | db {os.path.getsize(BENCH_DIR / 'bench.sqlite3') / 1e6:.1f} MB"
    except OSError:
        db_note = f" | db {os.environ.get('BENCH_DB_NAME', 'postgres')}"
    print(
        f"[done] manifest -> {out} | {len(student_sessions)} sessions, "
        f"total {time.time() - t0:.1f}s{db_note}"
    )


if __name__ == "__main__":
    if os.environ.get("BENCH_SKIP_COPY") != "1":
        copy_database()
    main()
