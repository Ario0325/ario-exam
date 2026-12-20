"""Create a complete, repeatable demo dataset for Ario.

Run ``python manage.py seed_demo``. Existing demo accounts and exams are
rebuilt, while unrelated data in the database is left untouched.
"""

from datetime import timedelta

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from Accounts_Module.models import User
from Attempts_Module.models import Attempt
from Attempts_Module.services import save_answers, start_attempt, submit_attempt
from Exams_Module.models import Bookmark, Exam
from Notifications_Module.models import Notification
from Notifications_Module.services import notify
from Questions_Module.models import Question
from Questions_Module.payloads import build_payload

PASSWORD = "ArioDemo1404!"

TEACHER_EMAIL = "azade.nouri@ario.example"
STUDENT_EMAIL = "sara.rezaei@ario.example"

STUDENTS = [
    ("mobina.rostami@ario.example", "مبینا رستمی", "مهندسی کامپیوتر", "تهران", "rose"),
    ("ali.kazemi@ario.example", "علی کاظمی", "مهندسی برق", "اصفهان", "amber"),
    ("sara.ahmadi@ario.example", "سارا احمدی", "ریاضی کاربردی", "شیراز", "primary"),
    ("reza.mohammadi@ario.example", "رضا محمدی", "مهندسی مکانیک", "مشهد", "teal"),
    ("neda.hosseini@ario.example", "ندا حسینی", "علوم داده", "تبریز", "violet"),
]

SUBJECT_TONES = ("primary", "teal", "amber", "violet", "rose")


def _auto_questions(exam):
    return [
        question
        for question in exam.questions.order_by("position", "id")
        if question.type not in {"essay", "upload"}
    ]


def _correct_response(question):
    key = question.answer_key or {}
    if question.type == "single":
        return key.get("correct_id")
    if question.type == "multi":
        return list(key.get("correct_ids") or [])
    if question.type == "truefalse":
        return bool(key.get("value"))
    if question.type == "fill":
        return [options[0] for options in key.get("accepts", []) if options]
    if question.type == "numeric":
        return key.get("value")
    if question.type == "short":
        accepts = key.get("accepts") or []
        return accepts[0] if accepts else "پاسخ نمونه"
    if question.type == "matching":
        return list(key.get("right_ids") or [])
    if question.type == "ordering":
        return list(key.get("order") or [])
    return None


def _wrong_response(question):
    key = question.answer_key or {}
    if question.type == "single":
        options = [option["id"] for option in question.payload.get("options", [])]
        correct = key.get("correct_id")
        return next((option for option in options if option != correct), correct)
    if question.type == "multi":
        return []
    if question.type == "truefalse":
        return not bool(key.get("value"))
    if question.type == "fill":
        return ["پاسخ نادرست"] * len(key.get("accepts", []))
    if question.type == "numeric":
        return float(key.get("value", 0)) + 100
    if question.type == "short":
        return "پاسخ نادرست"
    if question.type == "matching":
        return list(reversed(key.get("right_ids") or []))
    if question.type == "ordering":
        return list(reversed(key.get("order") or []))
    return None


class Command(BaseCommand):
    help = "Seed Ario with demo teachers, students, exams, attempts and notifications."

    @transaction.atomic
    def handle(self, *args, **options):
        now = timezone.now()
        teacher, _ = User.objects.update_or_create(
            email=TEACHER_EMAIL,
            defaults={
                "full_name": "آزاده نوری",
                "role": User.Role.TEACHER,
                "major": "مدرس ریاضی",
                "city": "تهران",
                "bio": "مدرس ریاضی و آمار با تجربه‌ی برگزاری آزمون‌های آنلاین.",
                "avatar_tone": User.AvatarTone.AMBER,
                "is_active": True,
            },
        )
        teacher.set_password(PASSWORD)
        teacher.save(update_fields=["password"])

        student, _ = User.objects.update_or_create(
            email=STUDENT_EMAIL,
            defaults={
                "full_name": "سارا رضایی",
                "role": User.Role.STUDENT,
                "student_code": "40212345",
                "major": "مهندسی کامپیوتر",
                "city": "تهران",
                "bio": "دانشجوی مهندسی کامپیوتر؛ علاقه‌مند به ریاضی و یادگیری ماشین.",
                "avatar_tone": User.AvatarTone.TEAL,
                "is_active": True,
            },
        )
        student.set_password(PASSWORD)
        student.save(update_fields=["password"])

        extra_students = []
        for index, (email, name, major, city, tone) in enumerate(STUDENTS):
            user, _ = User.objects.update_or_create(
                email=email,
                defaults={
                    "full_name": name,
                    "role": User.Role.STUDENT,
                    "student_code": f"4021{index + 100:04d}",
                    "major": major,
                    "city": city,
                    "avatar_tone": tone,
                    "is_active": True,
                },
            )
            user.set_password(PASSWORD)
            user.save(update_fields=["password"])
            extra_students.append(user)
        mobina, ali, sara_ahmadi, reza, neda = extra_students

        demo_users = [teacher, student, *extra_students]
        demo_slugs = [
            "riazi-omomi-2-moshtaq",
            "amar-va-ehtemal-karbordi",
            "barname-nevisi-pishrafte-python",
            "shabakehaye-kampiyuteri",
            "fizik-2",
            "mabani-hoosh-masnooei",
            "zaban-english-teknik",
            "amar-draft",
        ]
        Exam.objects.filter(slug__in=demo_slugs).delete()
        Notification.objects.filter(recipient__in=demo_users).delete()
        Bookmark.objects.filter(student__in=demo_users).delete()

        main_exam = self._build_main_exam(teacher, now)
        stats_exam = self._build_exam(
            teacher,
            slug="amar-va-ehtemal-karbordi",
            title="آمار و احتمال کاربردی",
            description="آزمون آمار و احتمال با تمرکز بر توزیع‌های گسسته، احتمال شرطی و استنباط آماری.",
            subject=Exam.Subject.STATISTICS,
            level=Exam.Level.INTERMEDIATE,
            duration=40,
            points=5,
            starts_at=now + timedelta(days=2),
            ends_at=now + timedelta(days=6),
            questions=self._stats_questions(),
        )
        python_exam = self._build_exam(
            teacher,
            slug="barname-nevisi-pishrafte-python",
            title="برنامه‌نویسی پیشرفته پایتون",
            description="آزمون پایتون شامل ساختار داده، توابع مرتبه‌بالا، مدیریت خطا و شی‌گرایی.",
            subject=Exam.Subject.PROGRAMMING,
            level=Exam.Level.ADVANCED,
            duration=60,
            points=5,
            questions=self._python_questions(),
        )
        network_exam = self._build_exam(
            teacher,
            slug="shabakehaye-kampiyuteri",
            title="شبکه‌های کامپیوتری",
            description="آزمون شبکه با پرسش‌هایی از لایه‌های TCP/IP، مسیریابی و پروتکل‌های کاربردی.",
            subject=Exam.Subject.NETWORK,
            level=Exam.Level.INTERMEDIATE,
            duration=45,
            points=5,
            questions=self._network_questions(),
        )
        physics_exam = self._build_exam(
            teacher,
            slug="fizik-2",
            title="فیزیک ۲ — الکتریسیته و مغناطیس",
            description="آزمون فیزیک ۲ شامل میدان الکتریکی، مدارها و القای مغناطیسی.",
            subject=Exam.Subject.PHYSICS,
            level=Exam.Level.INTERMEDIATE,
            duration=50,
            points=5,
            questions=self._physics_questions(),
        )
        ai_exam = self._build_exam(
            teacher,
            slug="mabani-hoosh-masnooei",
            title="مبانی هوش مصنوعی",
            description="آشنایی با مفاهیم یادگیری ماشین، شبکه‌های عصبی و ارزیابی مدل.",
            subject=Exam.Subject.PROGRAMMING,
            level=Exam.Level.INTRO,
            duration=30,
            points=5,
            questions=self._ai_questions(),
        )
        self._build_exam(
            teacher,
            slug="zaban-english-teknik",
            title="زبان انگلیسی تخصصی",
            description="آزمون واژگان و درک مطلب انگلیسی با تمرکز بر متون علمی و فنی.",
            subject=Exam.Subject.ENGLISH,
            level=Exam.Level.INTERMEDIATE,
            duration=30,
            points=5,
            questions=self._english_questions(),
        )
        self._build_exam(
            teacher,
            slug="amar-draft",
            title="آمار و احتمال — نسخه‌ی پیش‌نویس",
            description="پیش‌نویس آزمون آمار برای ترم آینده؛ هنوز منتشر نشده است.",
            subject=Exam.Subject.STATISTICS,
            level=Exam.Level.INTRO,
            duration=35,
            points=5,
            status=Exam.Status.DRAFT,
            questions=self._stats_questions()[:2],
        )

        main_scores = [
            (student, 0.9, 2, 0, None),
            (sara_ahmadi, 0.95, 1, 0, None),
            (ali, 0.75, 2, 3, "بررسی پاسخ تشریحی سؤال ۱۳"),
            (mobina, 0.55, 3, 0, "بررسی پاسخ تشریحی سؤال ۱۴"),
            (reza, 0.65, 3, 4, None),
        ]
        for user, ratio, days_ago, _wrong_extra, feedback in main_scores:
            attempt, _ = self._seed_attempt(
                main_exam,
                user,
                ratio=ratio,
                days_ago=days_ago,
                minutes=34,
                pending=bool(feedback),
                feedback=feedback,
            )
            if attempt is None:
                continue

        live_attempt = start_attempt(neda, main_exam)
        Attempt.objects.filter(pk=live_attempt.pk).update(
            started_at=now - timedelta(minutes=12),
            deadline_at=now + timedelta(minutes=33),
        )

        other_attempts = [
            (student, python_exam, 0.95, 4, 48),
            (student, physics_exam, 0.8, 7, 38),
            (student, ai_exam, 0.7, 10, 26),
            (student, network_exam, 0.85, 16, 41),
            (ali, python_exam, 0.6, 5, 52),
            (sara_ahmadi, python_exam, 0.85, 6, 44),
            (mobina, physics_exam, 0.7, 8, 35),
        ]
        for user, exam, ratio, days_ago, minutes in other_attempts:
            self._seed_attempt(
                exam,
                user,
                ratio=ratio,
                days_ago=days_ago,
                minutes=minutes,
            )

        network_exam.status = Exam.Status.CLOSED
        network_exam.ends_at = now - timedelta(days=1)
        network_exam.save(update_fields=["status", "ends_at", "updated_at"])

        Bookmark.objects.get_or_create(student=student, exam=main_exam)
        Bookmark.objects.get_or_create(student=student, exam=python_exam)
        Bookmark.objects.get_or_create(student=student, exam=ai_exam)

        notify(
            student,
            "ورود جدید به حساب تو",
            "ورود موفق از مرورگر Chrome در تهران. اگر این ورود از سوی تو نبوده، رمز عبور را تغییر بده.",
            kind=Notification.Kind.SECURITY,
            url="/settings/",
        )
        notify(
            student,
            "یادآوری: آزمون آمار و احتمال",
            "آزمون آمار و احتمال از دو روز دیگر آغاز می‌شود؛ پیش از شروع قوانین را مرور کن.",
            kind=Notification.Kind.REMINDER,
            url=stats_exam.get_absolute_url(),
        )
        notify(
            student,
            "به‌روزرسانی آریو: حالت تمرکز",
            "در صفحه‌ی آزمون می‌توانی هشدارهای مزاحم را خاموش کنی و تمرکزت را روی سؤال‌ها بگذاری.",
            kind=Notification.Kind.SYSTEM,
            url="/exams/",
        )
        notify(
            teacher,
            "گزارش ماهانه‌ی کلاس آماده است",
            "میانگین کلاس این ماه ۱۶.۸ از ۲۰ و نرخ تکمیل ۸۷٪ بوده است.",
            kind=Notification.Kind.RESULT,
            url=f"/teacher/exams/{main_exam.slug}/manage/",
        )
        notify(
            teacher,
            "۳ آزمون تازه در کاتالوگ",
            "آزمون‌های هوش مصنوعی، شبکه و فیزیک ۲ اکنون برای دانشجویان قابل شرکت هستند.",
            kind=Notification.Kind.SYSTEM,
            url="/exams/",
        )

        self._spread_notifications(demo_users, now)

        self.stdout.write("")
        self.stdout.write("Demo data is ready.")
        self.stdout.write("Teacher: " + TEACHER_EMAIL)
        self.stdout.write("Student: " + STUDENT_EMAIL)
        self.stdout.write("Password for all demo accounts: " + PASSWORD)
        self.stdout.write(
            f"Main exam: /exams/{main_exam.slug}/  |  Teacher panel: /teacher/"
        )

    # ------------------------------------------------------------------ exams

    def _build_exam(
        self,
        teacher,
        slug,
        title,
        description,
        subject,
        level,
        duration,
        points,
        questions,
        status=Exam.Status.PUBLISHED,
        starts_at=None,
        ends_at=None,
    ):
        exam = Exam.objects.create(
            teacher=teacher,
            slug=slug,
            title=title,
            description=description,
            subject=subject,
            level=level,
            duration_minutes=duration,
            attempts_allowed=0,
            shuffle_questions=False,
            shuffle_options=True,
            show_answers=True,
            status=status,
            starts_at=starts_at,
            ends_at=ends_at,
        )
        self._create_questions(exam, questions, points)
        return exam

    def _build_main_exam(self, teacher, now):
        exam = self._build_exam(
            teacher,
            slug="riazi-omomi-2-moshtaq",
            title="ریاضی عمومی ۲ — مشتق و کاربردها",
            description=(
                "آزمون جامع ریاضی عمومی ۲ شامل مشتق، قواعد مشتق‌گیری، حد و مقدمات انتگرال. "
                "هر ده نوع سؤال در این آزمون به کار رفته است."
            ),
            subject=Exam.Subject.MATH,
            level=Exam.Level.INTERMEDIATE,
            duration=45,
            points=5,
            starts_at=now - timedelta(days=3),
            ends_at=now + timedelta(days=2),
            questions=self._math_questions(),
        )
        return exam

    def _create_questions(self, exam, questions, points):
        for index, data in enumerate(questions, start=1):
            payload, answer_key = build_payload(data)
            Question.objects.create(
                exam=exam,
                client_id=f"q{index}",
                type=data["type"],
                stem=data["stem"],
                topic=data.get("topic", ""),
                points=data.get("points", points),
                position=index,
                payload=payload,
                answer_key=answer_key,
                explanation=data.get("explanation", ""),
            )

    # --------------------------------------------------------------- attempts

    def _seed_attempt(
        self,
        exam,
        user,
        ratio,
        days_ago,
        minutes,
        pending=False,
        feedback="",
    ):
        now = timezone.now()
        attempt = start_attempt(user, exam)
        auto = _auto_questions(exam)
        correct_total = round(len(auto) * ratio)
        responses = {}
        for index, question in enumerate(auto):
            responses[question.id] = (
                _correct_response(question)
                if index < correct_total
                else _wrong_response(question)
            )

        manual = [
            question
            for question in exam.questions.order_by("position")
            if question.type in {"essay", "upload"}
        ]
        if pending and manual:
            essay = next((item for item in manual if item.type == "essay"), manual[0])
            if essay.type == "essay":
                responses[essay.id] = (
                    "با استفاده از قضیه‌ی مقدار میانگین، نقطه‌ای مانند c وجود دارد که "
                    "مشتق تابع در آن برابر شیب خط واصل دو سر بازه است. برای مثال "
                    "f(x)=x^2 روی [0,2] نقطه‌ی c=1 را می‌دهد."
                )

        save_answers(attempt, responses)
        submit_attempt(attempt)

        started = now - timedelta(days=days_ago, hours=days_ago)
        submitted = started + timedelta(minutes=minutes)
        Attempt.objects.filter(pk=attempt.pk).update(
            started_at=started,
            submitted_at=submitted,
            deadline_at=started + timedelta(minutes=exam.duration_minutes),
        )
        attempt.refresh_from_db()

        if pending and feedback:
            answer = attempt.answers.filter(question__type="essay").first()
            if answer:
                answer.feedback = feedback
                answer.save(update_fields=["feedback", "updated_at"])
        return attempt, True

    def _spread_notifications(self, users, now):
        notifications = list(
            Notification.objects.filter(recipient__in=users).order_by("id")
        )
        for index, notification in enumerate(notifications):
            days = (index // 3) % 6
            Notification.objects.filter(pk=notification.pk).update(
                created_at=now - timedelta(days=days, hours=index % 12)
            )

    # -------------------------------------------------------------- questions

    def _math_questions(self):
        return [
            {
                "type": "single",
                "stem": "مشتق تابع f(x) = sin x کدام است؟",
                "topic": "مشتق توابع مثلثاتی",
                "options": [
                    {"text": "cos x", "correct": True},
                    {"text": "−cos x", "correct": False},
                    {"text": "−sin x", "correct": False},
                    {"text": "tan x", "correct": False},
                ],
                "explanation": "مشتق sin x برابر cos x است.",
            },
            {
                "type": "single",
                "stem": "حد عبارت (x² − 1)/(x − 1) وقتی x به ۱ میل می‌کند کدام است؟",
                "topic": "حد و پیوستگی",
                "options": [
                    {"text": "۲", "correct": True},
                    {"text": "۱", "correct": False},
                    {"text": "۰", "correct": False},
                    {"text": "بی‌نهایت", "correct": False},
                ],
                "explanation": "با تجزیه‌ی صورت، حد برابر x + 1 و در نتیجه ۲ است.",
            },
            {
                "type": "multi",
                "stem": "کدام توابع روی کل اعداد حقیقی پیوسته‌اند؟",
                "topic": "پیوستگی",
                "options": [
                    {"text": "چندجمله‌ای‌ها", "correct": True},
                    {"text": "sin x", "correct": True},
                    {"text": "قدر مطلق", "correct": True},
                    {"text": "جزء صحیح", "correct": False},
                ],
                "explanation": "تابع جزء صحیح در اعداد صحیح پرش دارد.",
            },
            {
                "type": "multi",
                "stem": "کدام مشتق‌ها درست نوشته شده‌اند؟",
                "topic": "قواعد مشتق‌گیری",
                "options": [
                    {"text": "(x²)′ = 2x", "correct": True},
                    {"text": "(eˣ)′ = eˣ", "correct": True},
                    {"text": "(ln x)′ = 1/x", "correct": True},
                    {"text": "(cos x)′ = sin x", "correct": False},
                ],
                "explanation": "مشتق cos x برابر −sin x است.",
            },
            {
                "type": "truefalse",
                "stem": "تابع f(x) = |x| در نقطه‌ی x = 0 مشتق‌پذیر است.",
                "topic": "مشتق‌پذیری",
                "answer": False,
                "explanation": "در x = 0 مشتق چپ و راست برابر نیستند.",
            },
            {
                "type": "truefalse",
                "stem": "اگر تابعی در یک نقطه مشتق‌پذیر باشد، در آن نقطه پیوسته است.",
                "topic": "پیوستگی و مشتق‌پذیری",
                "answer": True,
                "explanation": "مشتق‌پذیری شرط قوی‌تری از پیوستگی است.",
            },
            {
                "type": "fill",
                "stem": "مشتق تابع x³ برابر ____ است.",
                "topic": "قاعده‌ی توان",
                "accepts": ["3x^2", "3x²", "3 x^2"],
                "explanation": "با قاعده‌ی توان، مشتق x³ برابر 3x² است.",
            },
            {
                "type": "fill",
                "stem": "حد عبارت sin x / x وقتی x به ۰ میل می‌کند برابر ____ است.",
                "topic": "حدهای مهم",
                "accepts": ["1", "۱"],
                "explanation": "این حد یکی از حدهای مهم و برابر ۱ است.",
            },
            {
                "type": "numeric",
                "stem": "مقدار مشتق تابع f(x) = x² + 3x در نقطه‌ی x = 2 چقدر است؟",
                "topic": "مشتق در نقطه",
                "value": 7,
                "tolerance": 0.01,
                "unit": "",
                "explanation": "f′(x) = 2x + 3 و در x = 2 برابر ۷ است.",
            },
            {
                "type": "numeric",
                "stem": "مساحت زیر نمودار y = x از x = 0 تا x = 2 چند واحد مربع است؟",
                "topic": "انتگرال",
                "value": 2,
                "tolerance": 0.1,
                "unit": "واحد مربع",
                "explanation": "مساحت مثلث با قاعده و ارتفاع ۲ برابر ۲ است.",
            },
            {
                "type": "short",
                "stem": "مشتق تابع (2x + 1)² در نقطه‌ی x = 1 چقدر است؟",
                "topic": "قاعده‌ی زنجیره‌ای",
                "accepts": ["12", "۱۲"],
                "max_length": 20,
                "explanation": "با قاعده‌ی زنجیره‌ای: f′(x) = 4(2x + 1) و در x = 1 برابر ۱۲ است.",
            },
            {
                "type": "short",
                "stem": "مشتق تابع ln x در نقطه‌ی x = 1 برابر چند است؟",
                "topic": "مشتق لگاریتم",
                "accepts": ["1", "۱"],
                "max_length": 20,
                "explanation": "مشتق ln x برابر 1/x و در x = 1 برابر ۱ است.",
            },
            {
                "type": "essay",
                "stem": "قضیه‌ی مقدار میانگین را بیان کن و برای تابع f(x) = x² روی بازه‌ی [0, 2] یک مثال بزن.",
                "topic": "کاربردهای مشتق",
                "guide": "بیان قضیه، شرط پیوستگی و مشتق‌پذیری، و یافتن نقطه‌ی c.",
                "min_words": 30,
            },
            {
                "type": "essay",
                "stem": "مراحل رسم نمودار یک تابع را به ترتیب توضیح بده.",
                "topic": "تحلیل تابع",
                "guide": "دامنه، تقاطع‌ها، مشتق اول و دوم، نقاط بحرانی و رفتار در بی‌نهایت.",
                "min_words": 40,
            },
            {
                "type": "matching",
                "stem": "هر تابع را به مشتق آن وصل کن.",
                "topic": "مشتق توابع پایه",
                "pairs": [
                    {"left": "sin x", "right": "cos x"},
                    {"left": "cos x", "right": "−sin x"},
                    {"left": "eˣ", "right": "eˣ"},
                    {"left": "ln x", "right": "1/x"},
                ],
            },
            {
                "type": "matching",
                "stem": "هر تابع را به مشتق آن وصل کن.",
                "topic": "مشتق توان‌ها",
                "pairs": [
                    {"left": "x²", "right": "2x"},
                    {"left": "x³", "right": "3x²"},
                    {"left": "√x", "right": "1/(2√x)"},
                    {"left": "1/x", "right": "−1/x²"},
                ],
            },
            {
                "type": "ordering",
                "stem": "مراحل مشتق‌گیری با قاعده‌ی زنجیره‌ای را مرتب کن.",
                "topic": "قاعده‌ی زنجیره‌ای",
                "items": [
                    "تشخیص تابع درونی و بیرونی",
                    "مشتق‌گیری از تابع بیرونی",
                    "ضرب در مشتق تابع درونی",
                    "ساده‌سازی پاسخ",
                ],
            },
            {
                "type": "ordering",
                "stem": "مراحل حل یک حد را به ترتیب مرتب کن.",
                "topic": "حد و پیوستگی",
                "items": [
                    "جای‌گذاری مستقیم مقدار",
                    "تشخیص حالت مبهم",
                    "ساده‌سازی یا استفاده از هم‌ارزی",
                    "محاسبه‌ی حد نهایی",
                ],
            },
            {
                "type": "upload",
                "stem": "حل کامل سؤال ۹ را به صورت دست‌نویس یا تایپ‌شده بارگذاری کن.",
                "topic": "مشتق در نقطه",
                "exts": ["pdf", "jpg", "jpeg", "png"],
                "maxSize": 10,
            },
            {
                "type": "upload",
                "stem": "نمودار تابع f(x) = x³ − 3x را رسم و بارگذاری کن.",
                "topic": "تحلیل تابع",
                "exts": ["pdf", "jpg", "png"],
                "maxSize": 10,
            },
        ]

    def _stats_questions(self):
        return [
            {
                "type": "single",
                "stem": "اگر دو پیشامد مستقل باشند، احتمال رخ دادن هر دو برابر است با:",
                "topic": "احتمال",
                "options": [
                    {"text": "حاصل‌ضرب احتمال‌ها", "correct": True},
                    {"text": "مجموع احتمال‌ها", "correct": False},
                    {"text": "تفاضل احتمال‌ها", "correct": False},
                    {"text": "میانگین احتمال‌ها", "correct": False},
                ],
            },
            {
                "type": "truefalse",
                "stem": "میانگین یک توزیع نرمال با میانه‌ی آن برابر است.",
                "topic": "توزیع نرمال",
                "answer": True,
            },
            {
                "type": "numeric",
                "stem": "میانگین داده‌های ۲، ۴، ۶ و ۸ چند است؟",
                "topic": "شاخص‌های مرکزی",
                "value": 5,
                "tolerance": 0.01,
                "unit": "",
            },
            {
                "type": "multi",
                "stem": "کدام موارد از شاخص‌های پراکندگی هستند؟",
                "topic": "شاخص‌های پراکندگی",
                "options": [
                    {"text": "واریانس", "correct": True},
                    {"text": "انحراف معیار", "correct": True},
                    {"text": "دامنه", "correct": True},
                    {"text": "میانه", "correct": False},
                ],
            },
        ]

    def _python_questions(self):
        return [
            {
                "type": "single",
                "stem": "خروجی len({1, 2, 2, 3}) در پایتون چیست؟",
                "topic": "ساختار داده",
                "options": [
                    {"text": "۳", "correct": True},
                    {"text": "۴", "correct": False},
                    {"text": "۲", "correct": False},
                    {"text": "خطا", "correct": False},
                ],
            },
            {
                "type": "multi",
                "stem": "کدام انواع داده در پایتون تغییرناپذیر (immutable) هستند؟",
                "topic": "انواع داده",
                "options": [
                    {"text": "tuple", "correct": True},
                    {"text": "str", "correct": True},
                    {"text": "list", "correct": False},
                    {"text": "dict", "correct": False},
                ],
            },
            {
                "type": "short",
                "stem": "برای گرفتن ورودی متنی از کاربر از کدام تابع استفاده می‌کنیم؟",
                "topic": "ورودی و خروجی",
                "accepts": ["input", "input()"],
                "max_length": 40,
            },
            {
                "type": "essay",
                "stem": "تفاوت list و tuple را با مثال توضیح بده.",
                "topic": "ساختار داده",
                "guide": "تغییرپذیری، کاربرد و هزینه‌ی حافظه.",
                "min_words": 25,
            },
        ]

    def _network_questions(self):
        return [
            {
                "type": "single",
                "stem": "کدام پروتکل برای انتقال امن صفحات وب استفاده می‌شود؟",
                "topic": "پروتکل‌های وب",
                "options": [
                    {"text": "HTTPS", "correct": True},
                    {"text": "HTTP", "correct": False},
                    {"text": "FTP", "correct": False},
                    {"text": "SMTP", "correct": False},
                ],
            },
            {
                "type": "multi",
                "stem": "کدام موارد از لایه‌های مدل TCP/IP هستند؟",
                "topic": "مدل TCP/IP",
                "options": [
                    {"text": "لایه‌ی کاربرد", "correct": True},
                    {"text": "لایه‌ی انتقال", "correct": True},
                    {"text": "لایه‌ی شبکه", "correct": True},
                    {"text": "لایه‌ی نمایش", "correct": False},
                ],
            },
            {
                "type": "truefalse",
                "stem": "پروتکل TCP تحویل داده را تضمین می‌کند.",
                "topic": "لایه‌ی انتقال",
                "answer": True,
            },
            {
                "type": "numeric",
                "stem": "یک آدرس IPv4 از چند بیت تشکیل شده است؟",
                "topic": "آدرس‌دهی",
                "value": 32,
                "tolerance": 0,
                "unit": "بیت",
            },
        ]

    def _physics_questions(self):
        return [
            {
                "type": "single",
                "stem": "واحد میدان الکتریکی در SI کدام است؟",
                "topic": "الکتریسیته",
                "options": [
                    {"text": "ولت بر متر", "correct": True},
                    {"text": "آمپر", "correct": False},
                    {"text": "تسلا", "correct": False},
                    {"text": "وات", "correct": False},
                ],
            },
            {
                "type": "numeric",
                "stem": "اگر مقاومت مدار ۱۰ اهم و جریان ۲ آمپر باشد، ولتاژ چند ولت است؟",
                "topic": "مدارهای الکتریکی",
                "value": 20,
                "tolerance": 0.1,
                "unit": "ولت",
            },
            {
                "type": "truefalse",
                "stem": "قانون القای فارادی درباره‌ی رابطه‌ی تغییر شار مغناطیسی و نیروی محرکه است.",
                "topic": "القای مغناطیسی",
                "answer": True,
            },
            {
                "type": "multi",
                "stem": "کدام کمیت‌ها برداری هستند؟",
                "topic": "کمیت‌های فیزیکی",
                "options": [
                    {"text": "سرعت", "correct": True},
                    {"text": "شتاب", "correct": True},
                    {"text": "جرم", "correct": False},
                    {"text": "دما", "correct": False},
                ],
            },
        ]

    def _ai_questions(self):
        return [
            {
                "type": "single",
                "stem": "کدام روش زیر یادگیری با ناظر (supervised) است؟",
                "topic": "یادگیری ماشین",
                "options": [
                    {"text": "رگرسیون خطی", "correct": True},
                    {"text": "خوشه‌بندی k-means", "correct": False},
                    {"text": "تحلیل مؤلفه‌های اصلی", "correct": False},
                    {"text": "قواعد انجمنی", "correct": False},
                ],
            },
            {
                "type": "truefalse",
                "stem": "بیش‌برازش (overfitting) زمانی رخ می‌دهد که مدل روی داده‌ی آموزش خیلی خوب و روی داده‌ی تست ضعیف عمل کند.",
                "topic": "ارزیابی مدل",
                "answer": True,
            },
            {
                "type": "multi",
                "stem": "کدام معیارها برای مسائل طبقه‌بندی مناسب‌اند؟",
                "topic": "معیارهای ارزیابی",
                "options": [
                    {"text": "دقت", "correct": True},
                    {"text": "دقت و بازخوانی", "correct": True},
                    {"text": "F1", "correct": True},
                    {"text": "RMSE", "correct": False},
                ],
            },
            {
                "type": "ordering",
                "stem": "مراحل یک پروژه‌ی یادگیری ماشین را مرتب کن.",
                "topic": "چرخه‌ی پروژه",
                "items": [
                    "تعریف مسئله و جمع‌آوری داده",
                    "پیش‌پردازش و مهندسی ویژگی",
                    "آموزش مدل",
                    "ارزیابی و استقرار",
                ],
            },
        ]

    def _english_questions(self):
        return [
            {
                "type": "single",
                "stem": "Choose the correct word: The experiment was repeated to ensure its ____.",
                "topic": "Vocabulary",
                "options": [
                    {"text": "reliability", "correct": True},
                    {"text": "relativity", "correct": False},
                    {"text": "relief", "correct": False},
                    {"text": "relocation", "correct": False},
                ],
            },
            {
                "type": "multi",
                "stem": "Which words are synonyms of 'significant'?",
                "topic": "Vocabulary",
                "options": [
                    {"text": "important", "correct": True},
                    {"text": "notable", "correct": True},
                    {"text": "trivial", "correct": False},
                    {"text": "minor", "correct": False},
                ],
            },
            {
                "type": "truefalse",
                "stem": "The word 'data' is commonly used as a plural noun in academic English.",
                "topic": "Grammar",
                "answer": True,
            },
            {
                "type": "short",
                "stem": "Complete the sentence: The results ____ that the hypothesis was correct. (past tense of 'show')",
                "topic": "Grammar",
                "accepts": ["showed", "demonstrated", "indicated"],
                "max_length": 30,
            },
        ]
