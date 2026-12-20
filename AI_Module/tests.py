import io
import json
import urllib.error
import uuid
from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from Accounts_Module.models import User
from Attempts_Module.models import Answer, Attempt, Certificate
from Attempts_Module.services import manual_grade
from Exams_Module.models import Exam
from Notifications_Module.models import Notification
from Questions_Module.models import Question
from Questions_Module.payloads import build_payload

from . import client
from .exceptions import AIError
from .models import AIUsageLog
from .normalize import answer_summary, extract_generated, normalize_question
from .services import GradeOutcome, ai_grade_pending, generate_exam

AI_TEST_SETTINGS = {
    "AI_ENABLED": True,
    "AI_API_KEY": "fm_test_key_should_never_leak",
    "AI_BASE_URL": "https://example.test/v1",
    "AI_MODEL": "deepseek-v4.1-flash-1017",
    "AI_TIMEOUT": 30,
    "AI_MAX_RETRIES": 2,
    "AI_RETRY_MAX_WAIT": 5.0,
    "AI_RATE_LIMIT_CALLS": 30,
    "AI_RATE_LIMIT_WINDOW_MINUTES": 10,
    "AI_DAILY_TOKEN_LIMIT": 300_000,
    "AI_GRADE_BATCH_SIZE": 6,
    "AI_GRADE_ANSWER_MAX_CHARS": 1500,
    "AI_LOW_CONFIDENCE": 60,
}


def ai_result(data, prompt=100, completion=50):
    return client.AIResult(
        data=data,
        model="deepseek-v4.1-flash-1017",
        prompt_tokens=prompt,
        completion_tokens=completion,
        total_tokens=prompt + completion,
        cached_tokens=0,
        latency_ms=120,
    )


def envelope(content, finish="stop", usage=None):
    return {
        "model": "deepseek-v4.1-flash-1017",
        "choices": [
            {"message": {"role": "assistant", "content": content}, "finish_reason": finish}
        ],
        "usage": usage
        or {
            "prompt_tokens": 12,
            "completion_tokens": 7,
            "total_tokens": 19,
            "prompt_tokens_details": {"cached_tokens": 3},
        },
    }


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload if isinstance(payload, bytes) else json.dumps(payload).encode()

    def read(self, limit=-1):
        return self.payload

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def http_error(status, code="", message="boom", retry_after=None):
    body = json.dumps({"error": {"message": message, "type": "err", "code": code}}).encode()
    headers = {"Retry-After": str(retry_after)} if retry_after is not None else {}
    return urllib.error.HTTPError(
        "https://example.test/v1/chat/completions", status, message, headers, io.BytesIO(body)
    )


@override_settings(**AI_TEST_SETTINGS)
class AIClientTests(SimpleTestCase):
    def test_success_parses_json_and_usage(self):
        payload = envelope('{"ok": true}')
        with patch(
            "AI_Module.client.urllib.request.urlopen", return_value=FakeResponse(payload)
        ) as urlopen:
            result = client.chat_json("sys", "user", max_tokens=2048, temperature=0.0)
        self.assertEqual(result.data, {"ok": True})
        self.assertEqual(result.prompt_tokens, 12)
        self.assertEqual(result.completion_tokens, 7)
        self.assertEqual(result.total_tokens, 19)
        self.assertEqual(result.cached_tokens, 3)
        request = urlopen.call_args.args[0]
        body = json.loads(request.data.decode("utf-8"))
        self.assertEqual(body["response_format"], {"type": "json_object"})
        self.assertEqual(body["model"], "deepseek-v4.1-flash-1017")
        self.assertEqual(body["max_tokens"], 2048)
        self.assertIs(body["stream"], False)
        self.assertEqual([m["role"] for m in body["messages"]], ["system", "user"])
        self.assertEqual(request.headers["Authorization"], "Bearer fm_test_key_should_never_leak")

    def test_fenced_json_is_accepted(self):
        payload = envelope('```json\n{"a": 1}\n```')
        with patch("AI_Module.client.urllib.request.urlopen", return_value=FakeResponse(payload)):
            result = client.chat_json("s", "u", max_tokens=2048)
        self.assertEqual(result.data, {"a": 1})

    def test_json_inside_prose_is_extracted(self):
        payload = envelope('نتیجه: {"a": {"b": 2}} پایان')
        with patch("AI_Module.client.urllib.request.urlopen", return_value=FakeResponse(payload)):
            result = client.chat_json("s", "u", max_tokens=2048)
        self.assertEqual(result.data, {"a": {"b": 2}})

    def test_401_maps_to_auth_without_retry(self):
        with patch(
            "AI_Module.client.urllib.request.urlopen",
            side_effect=http_error(401, "invalid_api_key"),
        ) as urlopen, patch("AI_Module.client._sleep") as sleep:
            with self.assertRaises(AIError) as caught:
                client.chat_json("s", "u", max_tokens=2048)
        self.assertEqual(caught.exception.code, "auth")
        self.assertEqual(urlopen.call_count, 1)
        sleep.assert_not_called()

    def test_402_quota_is_not_retried(self):
        with patch(
            "AI_Module.client.urllib.request.urlopen",
            side_effect=http_error(402, "tokens_exhausted"),
        ) as urlopen:
            with self.assertRaises(AIError) as caught:
                client.chat_json("s", "u", max_tokens=2048)
        self.assertEqual(caught.exception.code, "quota")
        self.assertEqual(urlopen.call_count, 1)

    def test_429_retries_after_retry_after_header(self):
        success = FakeResponse(envelope('{"ok": true}'))
        with patch(
            "AI_Module.client.urllib.request.urlopen",
            side_effect=[http_error(429, "rate_limit_exceeded", retry_after=3), success],
        ) as urlopen, patch("AI_Module.client._sleep") as sleep:
            result = client.chat_json("s", "u", max_tokens=2048)
        self.assertEqual(result.data, {"ok": True})
        self.assertEqual(urlopen.call_count, 2)
        sleep.assert_called_once_with(3.0)

    def test_503_gives_up_after_configured_retries(self):
        with patch(
            "AI_Module.client.urllib.request.urlopen",
            side_effect=http_error(503, "model_temporarily_unavailable"),
        ) as urlopen, patch("AI_Module.client._sleep") as sleep:
            with self.assertRaises(AIError) as caught:
                client.chat_json("s", "u", max_tokens=2048)
        self.assertEqual(caught.exception.code, "unavailable")
        self.assertEqual(urlopen.call_count, 3)
        self.assertEqual(sleep.call_count, 2)

    def test_huge_retry_after_fails_fast_instead_of_waiting(self):
        with patch(
            "AI_Module.client.urllib.request.urlopen",
            side_effect=http_error(503, "service_under_maintenance", retry_after=1800),
        ) as urlopen, patch("AI_Module.client._sleep") as sleep:
            with self.assertRaises(AIError) as caught:
                client.chat_json("s", "u", max_tokens=2048)
        self.assertEqual(caught.exception.code, "unavailable")
        self.assertEqual(urlopen.call_count, 1)
        sleep.assert_not_called()

    def test_timeout_retries_then_reports_timeout(self):
        with patch(
            "AI_Module.client.urllib.request.urlopen", side_effect=TimeoutError()
        ) as urlopen, patch("AI_Module.client._sleep") as sleep:
            with self.assertRaises(AIError) as caught:
                client.chat_json("s", "u", max_tokens=2048)
        self.assertEqual(caught.exception.code, "timeout")
        self.assertEqual(urlopen.call_count, 3)
        self.assertEqual(sleep.call_count, 2)

    def test_network_error_maps_to_network(self):
        with patch(
            "AI_Module.client.urllib.request.urlopen",
            side_effect=urllib.error.URLError("dns failure"),
        ), patch("AI_Module.client._sleep"):
            with self.assertRaises(AIError) as caught:
                client.chat_json("s", "u", max_tokens=2048)
        self.assertEqual(caught.exception.code, "network")

    @override_settings(AI_API_KEY="")
    def test_missing_key_is_reported_without_network(self):
        with patch("AI_Module.client.urllib.request.urlopen") as urlopen:
            with self.assertRaises(AIError) as caught:
                client.chat_json("s", "u", max_tokens=2048)
        self.assertEqual(caught.exception.code, "not_configured")
        urlopen.assert_not_called()

    @override_settings(AI_ENABLED=False)
    def test_disabled_flag_blocks_calls(self):
        with patch("AI_Module.client.urllib.request.urlopen") as urlopen:
            with self.assertRaises(AIError) as caught:
                client.chat_json("s", "u", max_tokens=2048)
        self.assertEqual(caught.exception.code, "disabled")
        urlopen.assert_not_called()

    def test_length_finish_with_broken_json_reports_truncated(self):
        payload = envelope('{"questions": [', finish="length")
        with patch("AI_Module.client.urllib.request.urlopen", return_value=FakeResponse(payload)):
            with self.assertRaises(AIError) as caught:
                client.chat_json("s", "u", max_tokens=2048)
        self.assertEqual(caught.exception.code, "truncated")

    def test_non_json_content_reports_bad_response(self):
        payload = envelope("سلام! این هم پاسخ من.")
        with patch("AI_Module.client.urllib.request.urlopen", return_value=FakeResponse(payload)):
            with self.assertRaises(AIError) as caught:
                client.chat_json("s", "u", max_tokens=2048)
        self.assertEqual(caught.exception.code, "bad_response")

    def test_context_length_error_maps_to_too_long(self):
        with patch(
            "AI_Module.client.urllib.request.urlopen",
            side_effect=http_error(400, "context_length_exceeded"),
        ):
            with self.assertRaises(AIError) as caught:
                client.chat_json("s", "u", max_tokens=2048)
        self.assertEqual(caught.exception.code, "too_long")

    def test_error_detail_never_contains_api_key(self):
        with patch(
            "AI_Module.client.urllib.request.urlopen",
            side_effect=http_error(401, "invalid_api_key", "bad key"),
        ):
            with self.assertRaises(AIError) as caught:
                client.chat_json("s", "u", max_tokens=2048)
        self.assertNotIn("fm_test_key_should_never_leak", caught.exception.detail)
        self.assertNotIn("fm_test_key_should_never_leak", caught.exception.user_message)


class NormalizationTests(SimpleTestCase):
    def sample(self):
        return [
            {"t": "single", "s": "۲+۲ چند است؟", "k": "جمع", "p": 2, "o": ["۳", "۴", "۵", "۶"], "c": [2], "e": "۲+۲=۴"},
            {"t": "multi", "s": "کدام‌ها عدد اول‌اند؟", "k": "اعداد", "p": 3, "o": ["۲", "۳", "۴", "۶"], "c": [1, 2]},
            {"t": "truefalse", "s": "صفر زوج است.", "p": 1, "a": True},
            {"t": "fill", "s": "پایتخت ایران ___ است.", "p": 2, "ac": [["تهران"]]},
            {"t": "numeric", "s": "مساحت مربع ضلع ۳؟", "p": 2, "v": 9, "tol": 0, "u": "سانتی‌متر مربع"},
            {"t": "short", "s": "واحد نیرو؟", "p": 2, "ac": ["نیوتن", "Newton"]},
            {"t": "essay", "s": "قانون دوم نیوتن را توضیح بده.", "p": 5, "g": "ذکر F=ma و مثال", "mw": 30},
            {"t": "matching", "s": "هر مورد را تطبیق بده.", "p": 3, "pr": [{"l": "H2O", "r": "آب"}, {"l": "CO2", "r": "دی‌اکسید کربن"}]},
            {"t": "ordering", "s": "مراحل را مرتب کن.", "p": 2, "it": ["مشاهده", "فرضیه", "آزمایش"]},
        ]

    def test_all_nine_types_become_valid_builder_questions(self):
        for raw in self.sample():
            data = normalize_question(raw)
            payload, key = build_payload(data)
            self.assertEqual(data["type"], raw["t"])
            self.assertTrue(payload is not None and isinstance(key, dict))
        single = normalize_question(self.sample()[0])
        self.assertEqual([o["correct"] for o in single["options"]], [False, True, False, False])
        self.assertEqual(single["points"], 2)
        multi = normalize_question(self.sample()[1])
        self.assertEqual([o["correct"] for o in multi["options"]], [True, True, False, False])
        fill = normalize_question(self.sample()[3])
        self.assertEqual(fill["accepts"], [["تهران"]])

    def test_persian_digits_and_long_keys_are_accepted(self):
        data = normalize_question(
            {
                "type": "numeric",
                "stem": "مقدار x را بیابید.",
                "points": "۳",
                "value": "۲٫۵",
                "tolerance": "۰٫۱",
                "unit": "متر",
            }
        )
        self.assertEqual(data["points"], 3)
        self.assertEqual(data["value"], 2.5)
        self.assertEqual(data["tolerance"], 0.1)

    def test_options_as_flagged_dicts_are_accepted(self):
        data = normalize_question(
            {
                "type": "single",
                "stem": "کدام درست است؟",
                "options": [
                    {"text": "الف", "correct": False},
                    {"text": "ب", "correct": True},
                ],
            }
        )
        self.assertEqual([o["correct"] for o in data["options"]], [False, True])

    def test_limits_are_enforced(self):
        data = normalize_question(
            {"t": "short", "s": "س" * 5000, "p": 500, "ac": ["جواب"]}
        )
        self.assertEqual(data["points"], 100)
        self.assertEqual(len(data["stem"]), 4000)
        low = normalize_question({"t": "short", "s": "سؤال", "p": -3, "ac": ["جواب"]})
        self.assertEqual(low["points"], 1)

    def test_extract_skips_invalid_and_duplicate_questions(self):
        raw = self.sample()
        bad = {"t": "single", "s": "سؤال خراب", "o": ["الف", "ب"], "c": [1, 2]}
        duplicate = dict(raw[0])
        data = {
            "title": "آزمون تستی",
            "description": "توضیح",
            "questions": [raw[0], bad, duplicate, raw[2], raw[3], raw[4]],
        }
        result = extract_generated(data, count=3)
        self.assertEqual(len(result["questions"]), 3)
        self.assertEqual(result["skipped"], 2)
        self.assertEqual(result["title"], "آزمون تستی")
        self.assertEqual(result["questions"][0]["type"], "single")
        self.assertEqual(result["questions"][1]["type"], "truefalse")

    def test_extract_with_no_valid_question_raises(self):
        with self.assertRaises(AIError) as caught:
            extract_generated({"questions": [{"t": "single", "s": ""}]}, count=3)
        self.assertEqual(caught.exception.code, "bad_response")

    def test_answer_summary_covers_all_types(self):
        rows = [normalize_question(raw) for raw in self.sample()]
        self.assertEqual(answer_summary(rows[0]), "۴")
        self.assertEqual(answer_summary(rows[2]), "درست")
        self.assertEqual(answer_summary(rows[4]), "9.0 سانتی‌متر مربع")
        self.assertIn("نیوتن", answer_summary(rows[5]))
        self.assertIn("H2O", answer_summary(rows[7]))


def make_exam(teacher, title="آزمون هوش مصنوعی", **extra):
    return Exam.objects.create(teacher=teacher, title=title, slug="", **extra)


def add_question(exam, data, position):
    payload, key = build_payload(data)
    return Question.objects.create(
        exam=exam,
        client_id=uuid.uuid4().hex,
        type=data["type"],
        stem=data.get("stem", "متن سؤال"),
        topic=data.get("topic", ""),
        points=data.get("points", 5),
        position=position,
        payload=payload,
        answer_key=key,
        explanation=data.get("explanation", ""),
    )


def make_attempt(exam, student, answers, *, needs_review=True, attempt_no=1):
    attempt = Attempt.objects.create(
        exam=exam,
        student=student,
        attempt_no=attempt_no,
        status=Attempt.Status.SUBMITTED,
        deadline_at=timezone.now() + timedelta(hours=1),
        submitted_at=timezone.now(),
        needs_review=needs_review,
        max_score=Decimal(str(exam.total_points)),
        question_order=list(
            exam.questions.order_by("position").values_list("id", flat=True)
        ),
    )
    for question, response, extra in answers:
        Answer.objects.create(attempt=attempt, question=question, response=response, **extra)
    return attempt


ESSAY = {
    "type": "essay",
    "stem": "مشتق را توضیح بده.",
    "points": 5,
    "guide": "تعریف مشتق و یک مثال",
    "explanation": "مشتق نرخ تغییر است.",
    "topic": "مشتق",
}
SINGLE = {
    "type": "single",
    "stem": "مشتق x² چند است؟",
    "points": 2,
    "options": [
        {"text": "x", "correct": False},
        {"text": "2x", "correct": True},
        {"text": "x²", "correct": False},
    ],
    "explanation": "قاعده توان",
}


@override_settings(**AI_TEST_SETTINGS)
class AIBaseTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.teacher = User.objects.create_user(
            email="ai.teacher@test.local",
            password="TestPass1404!",
            full_name="معلم هوش مصنوعی",
            role=User.Role.TEACHER,
        )
        cls.other_teacher = User.objects.create_user(
            email="ai.other@test.local",
            password="TestPass1404!",
            full_name="معلم دیگر",
            role=User.Role.TEACHER,
        )
        cls.student = User.objects.create_user(
            email="ai.student@test.local",
            password="TestPass1404!",
            full_name="دانشجوی هوش مصنوعی",
            role=User.Role.STUDENT,
        )


class GenerationServiceTests(AIBaseTestCase):
    def generated_payload(self):
        return {
            "title": "آزمون مشتق",
            "description": "آزمون کوتاه مشتق",
            "questions": [
                {
                    "t": "single",
                    "s": "مشتق x² چند است؟",
                    "k": "توان",
                    "p": 2,
                    "o": ["x", "2x", "x²", "2"],
                    "c": [2],
                    "e": "قاعده توان",
                },
                {
                    "t": "essay",
                    "s": "کاربرد مشتق را توضیح بده.",
                    "k": "کاربرد",
                    "p": 5,
                    "g": "ذکر سرعت لحظه‌ای",
                    "mw": 20,
                },
            ],
        }

    @patch("AI_Module.client.chat_json")
    def test_generate_exam_makes_one_compact_call_and_logs_usage(self, chat):
        chat.return_value = ai_result(self.generated_payload(), prompt=420, completion=310)
        result = generate_exam(
            self.teacher,
            prompt="آزمون مشتق طراحی کن",
            count=2,
            types=("single", "essay"),
            subject="math",
            level="intermediate",
        )
        self.assertEqual(chat.call_count, 1)
        system = chat.call_args.args[0]
        user = chat.call_args.args[1]
        self.assertIn('"single"', system)
        self.assertIn('"essay"', system)
        self.assertNotIn('"matching"', system)
        self.assertIn("آزمون مشتق طراحی کن", user)
        self.assertIn("تعداد دقیق سؤال: 2", user)
        self.assertEqual(chat.call_args.kwargs["temperature"], 0.4)
        self.assertGreaterEqual(chat.call_args.kwargs["max_tokens"], 2048)
        self.assertLessEqual(chat.call_args.kwargs["max_tokens"], 8192)
        self.assertEqual(len(result["questions"]), 2)
        self.assertEqual(result["title"], "آزمون مشتق")
        log = AIUsageLog.objects.get(teacher=self.teacher)
        self.assertEqual(log.kind, AIUsageLog.Kind.GENERATE)
        self.assertEqual(log.total_tokens, 730)
        self.assertTrue(log.success)

    @patch("AI_Module.client.chat_json")
    def test_provider_failure_is_logged_and_reraised(self, chat):
        chat.side_effect = AIError("rate_limit", "سرویس شلوغ است")
        with self.assertRaises(AIError):
            generate_exam(
                self.teacher,
                prompt="آزمون مشتق",
                count=2,
                types=("single",),
                subject="math",
                level="intermediate",
            )
        log = AIUsageLog.objects.get(teacher=self.teacher)
        self.assertFalse(log.success)
        self.assertEqual(log.error_code, "rate_limit")
        self.assertEqual(log.total_tokens, 0)

    @override_settings(AI_RATE_LIMIT_CALLS=2)
    @patch("AI_Module.client.chat_json")
    def test_call_window_quota_blocks_before_calling(self, chat):
        for _ in range(2):
            AIUsageLog.objects.create(
                teacher=self.teacher, kind=AIUsageLog.Kind.GENERATE, model="m"
            )
        with self.assertRaises(AIError) as caught:
            generate_exam(
                self.teacher,
                prompt="آزمون مشتق",
                count=2,
                types=("single",),
                subject="math",
                level="intermediate",
            )
        self.assertEqual(caught.exception.code, "quota")
        chat.assert_not_called()

    @override_settings(AI_DAILY_TOKEN_LIMIT=100)
    @patch("AI_Module.client.chat_json")
    def test_daily_token_budget_blocks_before_calling(self, chat):
        AIUsageLog.objects.create(
            teacher=self.teacher,
            kind=AIUsageLog.Kind.GRADE,
            model="m",
            total_tokens=150,
        )
        with self.assertRaises(AIError) as caught:
            generate_exam(
                self.teacher,
                prompt="آزمون مشتق",
                count=2,
                types=("single",),
                subject="math",
                level="intermediate",
            )
        self.assertEqual(caught.exception.code, "quota")
        chat.assert_not_called()

    @override_settings(AI_API_KEY="")
    @patch("AI_Module.client.chat_json")
    def test_not_configured_raises_before_calling(self, chat):
        with self.assertRaises(AIError) as caught:
            generate_exam(
                self.teacher,
                prompt="آزمون مشتق",
                count=2,
                types=("single",),
                subject="math",
                level="intermediate",
            )
        self.assertEqual(caught.exception.code, "not_configured")
        chat.assert_not_called()


class AIStudioViewTests(AIBaseTestCase):
    def generated_payload(self):
        return GenerationServiceTests.generated_payload(self)

    def post_generate(self, **overrides):
        data = {
            "prompt": "آزمون کوتاهی از مشتق طراحی کن",
            "count": "2",
            "types": ["single", "essay"],
            "subject": "math",
            "level": "intermediate",
            "duration": "40",
        }
        data.update(overrides)
        return self.client.post(reverse("ai:generate"), data)

    def test_studio_requires_teacher_role(self):
        url = reverse("ai:studio")
        response = self.client.get(url)
        self.assertEqual(response.status_code, 302)
        self.client.force_login(self.student)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.client.force_login(self.teacher)
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "دستیار هوش مصنوعی")
        self.assertContains(response, reverse("ai:generate"))
        self.assertContains(response, "ایده‌ی آماده")
        self.assertNotContains(response, "fm_test_key_should_never_leak")

    @patch("AI_Module.client.chat_json")
    def test_invalid_form_never_calls_the_api(self, chat):
        self.client.force_login(self.teacher)
        response = self.post_generate(prompt="", count="99", types=[])
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "حداقل ۵ نویسه")
        self.assertContains(response, "تعداد سؤال باید بین")
        chat.assert_not_called()
        self.assertNotIn("ai_generation_preview", self.client.session)

    @patch("AI_Module.client.chat_json")
    def test_generate_renders_preview_and_stores_it_in_session(self, chat):
        chat.return_value = ai_result(self.generated_payload())
        self.client.force_login(self.teacher)
        response = self.post_generate()
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "پیش‌نمایش آزمون طراحی‌شده")
        self.assertContains(response, "آزمون مشتق")
        self.assertContains(response, "مشتق x² چند است؟")
        self.assertContains(response, "ایجاد آزمون پیش‌نویس و ویرایش")
        self.assertContains(response, "۴۰ دقیقه")
        self.assertContains(response, "۲ سؤال • ۷ امتیاز")
        preview = self.client.session["ai_generation_preview"]
        self.assertEqual(len(preview["questions"]), 2)
        self.assertEqual(preview["settings"], {"subject": "math", "level": "intermediate", "duration": 40})
        self.assertEqual(AIUsageLog.objects.filter(teacher=self.teacher).count(), 1)

    @patch("AI_Module.client.chat_json")
    def test_provider_error_renders_message_and_no_preview(self, chat):
        chat.side_effect = AIError("rate_limit", "سرویس هوش مصنوعی شلوغ است؛ کمی بعد تلاش کن.")
        self.client.force_login(self.teacher)
        response = self.post_generate()
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "سرویس هوش مصنوعی شلوغ است")
        self.assertNotIn("ai_generation_preview", self.client.session)
        self.assertTrue(AIUsageLog.objects.filter(success=False, error_code="rate_limit").exists())

    @patch("AI_Module.client.chat_json")
    def test_create_exam_from_selected_preview_questions(self, chat):
        chat.return_value = ai_result(self.generated_payload())
        self.client.force_login(self.teacher)
        self.post_generate()
        token = self.client.session["ai_generation_preview"]["token"]
        response = self.client.post(
            reverse("ai:create"),
            {
                "token": token,
                "selected": ["1"],
                "title": "آزمون ویرایش‌شده",
                "description": "توضیح نهایی",
            },
        )
        exam = Exam.objects.get(teacher=self.teacher)
        self.assertRedirects(response, reverse("exams:builder_edit", kwargs={"slug": exam.slug}))
        self.assertEqual(exam.title, "آزمون ویرایش‌شده")
        self.assertEqual(exam.description, "توضیح نهایی")
        self.assertEqual(exam.status, Exam.Status.DRAFT)
        self.assertEqual(exam.subject, Exam.Subject.MATH)
        self.assertEqual(exam.level, Exam.Level.INTERMEDIATE)
        self.assertEqual(exam.duration_minutes, 40)
        self.assertEqual(exam.questions.count(), 1)
        question = exam.questions.get()
        self.assertEqual(question.type, "single")
        self.assertEqual(question.answer_key, {"correct_id": "o2"})
        self.assertNotIn("ai_generation_preview", self.client.session)

    @patch("AI_Module.client.chat_json")
    def test_create_with_wrong_or_expired_token_redirects(self, chat):
        self.client.force_login(self.teacher)
        response = self.client.post(
            reverse("ai:create"), {"token": "nope", "selected": ["1"], "title": "x"}
        )
        self.assertRedirects(response, reverse("ai:studio"))
        self.assertFalse(Exam.objects.filter(teacher=self.teacher).exists())
        chat.assert_not_called()

    @patch("AI_Module.client.chat_json")
    def test_create_without_selection_rerenders_preview_with_error(self, chat):
        chat.return_value = ai_result(self.generated_payload())
        self.client.force_login(self.teacher)
        self.post_generate()
        token = self.client.session["ai_generation_preview"]["token"]
        response = self.client.post(reverse("ai:create"), {"token": token, "title": "x"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "حداقل یک سؤال را برای ساخت آزمون انتخاب کن")
        self.assertFalse(Exam.objects.filter(teacher=self.teacher).exists())
        self.assertIn("ai_generation_preview", self.client.session)

    @patch("AI_Module.client.chat_json")
    def test_append_questions_to_existing_unlocked_exam(self, chat):
        exam = make_exam(self.teacher, title="آزمون موجود")
        add_question(exam, SINGLE, 1)
        chat.return_value = ai_result(self.generated_payload())
        self.client.force_login(self.teacher)
        response = self.post_generate(target_exam=exam.slug)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "افزودن به آزمون و ویرایش")
        token = self.client.session["ai_generation_preview"]["token"]
        response = self.client.post(
            reverse("ai:create"), {"token": token, "selected": ["2"], "title": "ignored"}
        )
        self.assertRedirects(response, reverse("exams:builder_edit", kwargs={"slug": exam.slug}))
        self.assertEqual(exam.questions.count(), 2)
        self.assertEqual(exam.title, "آزمون موجود")
        newest = exam.questions.order_by("-position").first()
        self.assertEqual(newest.type, "essay")
        self.assertEqual(newest.position, 2)

    @patch("AI_Module.client.chat_json")
    def test_locked_exam_is_never_appended_to(self, chat):
        exam = make_exam(self.teacher, title="آزمون قفل")
        question = add_question(exam, SINGLE, 1)
        make_attempt(exam, self.student, [(question, "o2", {"awarded_points": Decimal("2"), "is_correct": True})], needs_review=False)
        chat.return_value = ai_result(self.generated_payload())
        self.client.force_login(self.teacher)
        response = self.client.get(reverse("ai:studio"), {"exam": exam.slug})
        self.assertContains(response, "قفل است")
        response = self.post_generate(target_exam=exam.slug)
        self.assertEqual(response.status_code, 200)
        preview = self.client.session["ai_generation_preview"]
        self.assertEqual(preview["target_exam"], "")
        self.client.post(
            reverse("ai:create"),
            {"token": preview["token"], "selected": ["1", "2"], "title": "آزمون تازه"},
        )
        self.assertEqual(exam.questions.count(), 1)
        self.assertEqual(Exam.objects.filter(teacher=self.teacher).count(), 2)

    @patch("AI_Module.client.chat_json")
    def test_other_teachers_exam_slug_is_ignored(self, chat):
        foreign = make_exam(self.other_teacher, title="آزمون دیگری")
        chat.return_value = ai_result(self.generated_payload())
        self.client.force_login(self.teacher)
        self.post_generate(target_exam=foreign.slug)
        preview = self.client.session["ai_generation_preview"]
        self.assertEqual(preview["target_exam"], "")
        self.client.post(
            reverse("ai:create"),
            {"token": preview["token"], "selected": ["1"], "title": "آزمون من"},
        )
        foreign.refresh_from_db()
        self.assertEqual(foreign.questions.count(), 0)
        self.assertTrue(Exam.objects.filter(teacher=self.teacher, title="آزمون من").exists())

    def test_create_endpoint_rejects_get(self):
        self.client.force_login(self.teacher)
        self.assertEqual(self.client.get(reverse("ai:create")).status_code, 405)

    def test_studio_shows_todays_usage(self):
        AIUsageLog.objects.create(
            teacher=self.teacher,
            kind=AIUsageLog.Kind.GENERATE,
            model="m",
            total_tokens=321,
        )
        self.client.force_login(self.teacher)
        response = self.client.get(reverse("ai:studio"))
        self.assertContains(response, "۳۲۱")


class AIGradingTests(AIBaseTestCase):
    def essay_exam(self):
        exam = make_exam(self.teacher, title="آزمون تشریحی")
        essay = add_question(exam, ESSAY, 1)
        single = add_question(exam, SINGLE, 2)
        return exam, essay, single

    def test_ai_grade_updates_attempt_and_notifies_once(self):
        exam, essay, single = self.essay_exam()
        attempt = make_attempt(
            exam,
            self.student,
            [
                (essay, "مشتق نرخ تغییر لحظه‌ای است؛ مثال: سرعت.", {}),
                (single, "o2", {"awarded_points": Decimal("2"), "is_correct": True, "graded_by": "auto"}),
            ],
        )
        answer = attempt.answers.get(question=essay)
        with patch("AI_Module.client.chat_json") as chat:
            chat.return_value = ai_result(
                {"g": [{"i": answer.pk, "p": 4.5, "c": 92, "f": "پاسخ دقیق بود."}]},
                prompt=200,
                completion=60,
            )
            outcome = ai_grade_pending(exam, self.teacher)
        self.assertEqual(chat.call_count, 1)
        self.assertEqual(outcome.ai_graded, 1)
        self.assertEqual(outcome.blank_graded, 0)
        self.assertEqual(outcome.attempts_touched, 1)
        self.assertEqual(outcome.remaining_pending, 0)
        answer.refresh_from_db()
        self.assertEqual(answer.awarded_points, Decimal("4.50"))
        self.assertFalse(answer.is_correct)
        self.assertEqual(answer.graded_by, Answer.GradedBy.AI)
        self.assertEqual(answer.ai_confidence, 92)
        self.assertEqual(answer.feedback, "پاسخ دقیق بود.")
        attempt.refresh_from_db()
        self.assertEqual(attempt.status, Attempt.Status.GRADED)
        self.assertFalse(attempt.needs_review)
        self.assertEqual(attempt.score, Decimal("6.50"))
        self.assertEqual(
            Notification.objects.filter(recipient=self.student, kind=Notification.Kind.RESULT).count(),
            1,
        )
        log = AIUsageLog.objects.get(kind=AIUsageLog.Kind.GRADE)
        self.assertEqual(log.total_tokens, 260)
        user_prompt = chat.call_args.args[1]
        self.assertIn(str(answer.pk), user_prompt)
        self.assertIn("راهنمای تصحیح", user_prompt)
        self.assertIn("مشتق نرخ تغییر لحظه‌ای است", user_prompt)
        self.assertNotIn("مشتق x² چند است؟", user_prompt)

    def test_blank_answer_is_zeroed_without_calling_the_model(self):
        exam, essay, _ = self.essay_exam()
        attempt = make_attempt(exam, self.student, [(essay, "   ", {})])
        answer = attempt.answers.get()
        with patch("AI_Module.client.chat_json") as chat:
            outcome = ai_grade_pending(exam, self.teacher)
        chat.assert_not_called()
        self.assertEqual(outcome.blank_graded, 1)
        self.assertEqual(outcome.ai_graded, 0)
        answer.refresh_from_db()
        self.assertEqual(answer.awarded_points, Decimal("0"))
        self.assertEqual(answer.graded_by, Answer.GradedBy.AI)
        self.assertTrue(answer.feedback)
        attempt.refresh_from_db()
        self.assertEqual(attempt.status, Attempt.Status.GRADED)

    def test_upload_answer_with_file_stays_for_manual_review(self):
        exam = make_exam(self.teacher, title="آزمون فایلی")
        upload = add_question(
            exam, {"type": "upload", "stem": "فایل را بارگذاری کن", "points": 4}, 1
        )
        attempt = make_attempt(
            exam, self.student, [(upload, {}, {"file": "uploads/attempts/test/answer.pdf"})]
        )
        answer = attempt.answers.get()
        with patch("AI_Module.client.chat_json") as chat:
            outcome = ai_grade_pending(exam, self.teacher)
        chat.assert_not_called()
        self.assertEqual(outcome.skipped_files, 1)
        self.assertEqual(outcome.total_graded, 0)
        self.assertEqual(outcome.remaining_pending, 1)
        answer.refresh_from_db()
        self.assertIsNone(answer.awarded_points)

    @override_settings(AI_GRADE_BATCH_SIZE=3)
    def test_answers_are_batched_per_attempt(self):
        exam = make_exam(self.teacher, title="آزمون دسته‌ای")
        questions = [
            add_question(exam, {**ESSAY, "stem": f"سؤال {index}"}, index)
            for index in range(1, 9)
        ]
        attempt = make_attempt(
            exam,
            self.student,
            [(question, f"پاسخ دانشجو برای سؤال {index}", {}) for index, question in enumerate(questions, 1)],
        )
        sizes = []

        def fake_chat(system, user, **kwargs):
            items = json.loads(user.split("پاسخ‌ها (JSON):\n", 1)[1])
            sizes.append(len(items))
            return ai_result({"g": [{"i": item["i"], "p": 2, "c": 90, "f": "خوب"} for item in items]})

        with patch("AI_Module.client.chat_json", side_effect=fake_chat) as chat:
            outcome = ai_grade_pending(exam, self.teacher)
        self.assertEqual(sizes, [3, 3, 2])
        self.assertEqual(chat.call_count, 3)
        self.assertEqual(outcome.ai_graded, 8)
        self.assertEqual(outcome.attempts_touched, 1)
        attempt.refresh_from_db()
        self.assertEqual(attempt.status, Attempt.Status.GRADED)
        self.assertEqual(attempt.score, Decimal("16.00"))
        self.assertEqual(
            Notification.objects.filter(recipient=self.student, kind=Notification.Kind.RESULT).count(),
            1,
        )

    def test_invalid_rows_are_clamped_and_missing_rows_stay_pending(self):
        exam, essay, single = self.essay_exam()
        second = add_question(exam, {**ESSAY, "stem": "سؤال دوم"}, 3)
        attempt = make_attempt(
            exam,
            self.student,
            [
                (essay, "پاسخ اول", {}),
                (single, "o1", {}),
                (second, "پاسخ دوم", {}),
            ],
        )
        first_answer = attempt.answers.get(question=essay)
        second_answer = attempt.answers.get(question=second)
        with patch("AI_Module.client.chat_json") as chat:
            chat.return_value = ai_result(
                {
                    "g": [
                        {"i": first_answer.pk, "p": 99, "c": 250, "f": "x" * 900},
                        {"i": 999999, "p": 1, "c": 50, "f": "نامعتبر"},
                        {"i": second_answer.pk, "p": "not-a-number"},
                    ]
                }
            )
            outcome = ai_grade_pending(exam, self.teacher)
        self.assertEqual(outcome.ai_graded, 1)
        self.assertEqual(outcome.remaining_pending, 2)
        first_answer.refresh_from_db()
        self.assertEqual(first_answer.awarded_points, Decimal("5.00"))
        self.assertTrue(first_answer.is_correct)
        self.assertEqual(first_answer.ai_confidence, 100)
        self.assertEqual(len(first_answer.feedback), 500)
        second_answer.refresh_from_db()
        self.assertIsNone(second_answer.awarded_points)
        attempt.refresh_from_db()
        self.assertTrue(attempt.needs_review)
        self.assertEqual(attempt.status, Attempt.Status.SUBMITTED)

    def test_malformed_response_leaves_answers_pending(self):
        exam, essay, _ = self.essay_exam()
        attempt = make_attempt(exam, self.student, [(essay, "پاسخ من", {})])
        with patch("AI_Module.client.chat_json", return_value=ai_result({"unexpected": []})):
            outcome = ai_grade_pending(exam, self.teacher)
        self.assertEqual(outcome.error_code, "bad_response")
        self.assertEqual(outcome.total_graded, 0)
        self.assertEqual(outcome.remaining_pending, 1)
        self.assertIsNone(attempt.answers.get().awarded_points)

    def test_midway_failure_keeps_partial_grades(self):
        exam, essay, _ = self.essay_exam()
        first = make_attempt(exam, self.student, [(essay, "پاسخ دانشجوی اول", {})], attempt_no=1)
        other_student = User.objects.create_user(
            email="ai.student2@test.local",
            password="TestPass1404!",
            full_name="دانشجوی دوم",
            role=User.Role.STUDENT,
        )
        second = make_attempt(exam, other_student, [(essay, "پاسخ دانشجوی دوم", {})], attempt_no=1)
        calls = {"n": 0}

        def fake_chat(system, user, **kwargs):
            calls["n"] += 1
            if calls["n"] == 1:
                items = json.loads(user.split("پاسخ‌ها (JSON):\n", 1)[1])
                return ai_result(
                    {"g": [{"i": items[0]["i"], "p": 3, "c": 80, "f": "ناقص"}]}
                )
            raise AIError("unavailable", "سرویس موقتاً در دسترس نیست")

        with patch("AI_Module.client.chat_json", side_effect=fake_chat):
            outcome = ai_grade_pending(exam, self.teacher)
        self.assertEqual(outcome.ai_graded, 1)
        self.assertEqual(outcome.error_code, "unavailable")
        self.assertIn("در دسترس نیست", outcome.error_message)
        self.assertEqual(outcome.remaining_pending, 1)
        first.refresh_from_db()
        second.refresh_from_db()
        self.assertEqual(
            {first.status, second.status},
            {Attempt.Status.SUBMITTED, Attempt.Status.GRADED},
        )
        graded = first if first.status == Attempt.Status.GRADED else second
        pending = second if graded is first else first
        self.assertEqual(graded.answers.get().awarded_points, Decimal("3"))
        self.assertIsNone(pending.answers.get().awarded_points)

    def test_teacher_grade_is_never_overwritten_by_ai(self):
        exam, essay, _ = self.essay_exam()
        attempt = make_attempt(
            exam,
            self.student,
            [(essay, "پاسخ من", {"awarded_points": Decimal("3"), "is_correct": False, "graded_by": "teacher", "feedback": "نظر معلم"})],
            needs_review=False,
        )
        with patch("AI_Module.client.chat_json") as chat:
            outcome = ai_grade_pending(exam, self.teacher)
        chat.assert_not_called()
        self.assertEqual(outcome.total_graded, 0)
        answer = attempt.answers.get()
        self.assertEqual(answer.awarded_points, Decimal("3"))
        self.assertEqual(answer.graded_by, "teacher")
        self.assertEqual(answer.feedback, "نظر معلم")

    def test_manual_override_after_ai_grade_marks_teacher(self):
        exam, essay, _ = self.essay_exam()
        attempt = make_attempt(exam, self.student, [(essay, "پاسخ من", {})])
        answer = attempt.answers.get()
        with patch(
            "AI_Module.client.chat_json",
            return_value=ai_result({"g": [{"i": answer.pk, "p": 2, "c": 95, "f": "متوسط"}]}),
        ):
            ai_grade_pending(exam, self.teacher)
        answer.refresh_from_db()
        self.assertEqual(answer.graded_by, Answer.GradedBy.AI)
        manual_grade(answer, 5, "بازبینی معلم")
        answer.refresh_from_db()
        self.assertEqual(answer.graded_by, Answer.GradedBy.TEACHER)
        self.assertIsNone(answer.ai_confidence)
        self.assertEqual(answer.awarded_points, Decimal("5"))
        self.assertTrue(answer.is_correct)
        attempt.refresh_from_db()
        self.assertEqual(attempt.score, Decimal("5.00"))
        self.assertEqual(attempt.status, Attempt.Status.GRADED)

    def test_quota_exhaustion_reports_error_without_calls(self):
        exam, essay, _ = self.essay_exam()
        make_attempt(exam, self.student, [(essay, "پاسخ من", {})])
        AIUsageLog.objects.create(
            teacher=self.teacher, kind=AIUsageLog.Kind.GRADE, model="m", total_tokens=10
        )
        with override_settings(AI_RATE_LIMIT_CALLS=1), patch("AI_Module.client.chat_json") as chat:
            outcome = ai_grade_pending(exam, self.teacher)
        chat.assert_not_called()
        self.assertEqual(outcome.error_code, "quota")
        self.assertEqual(outcome.remaining_pending, 1)
        self.assertTrue(outcome.error_message)

    def test_unconfigured_ai_reports_error(self):
        exam, essay, _ = self.essay_exam()
        make_attempt(exam, self.student, [(essay, "پاسخ من", {})])
        with override_settings(AI_API_KEY=""), patch("AI_Module.client.chat_json") as chat:
            outcome = ai_grade_pending(exam, self.teacher)
        chat.assert_not_called()
        self.assertEqual(outcome.error_code, "not_configured")

    def test_ai_grade_view_permissions_and_ownership(self):
        exam, essay, _ = self.essay_exam()
        url = reverse("exams:ai_grade", kwargs={"slug": exam.slug})
        self.client.force_login(self.student)
        self.assertEqual(self.client.post(url).status_code, 403)
        self.client.force_login(self.other_teacher)
        self.assertEqual(self.client.post(url).status_code, 404)

    def test_ai_grade_view_reports_summary_and_redirects(self):
        exam, _, _ = self.essay_exam()
        self.client.force_login(self.teacher)
        url = reverse("exams:ai_grade", kwargs={"slug": exam.slug})
        outcome = GradeOutcome(ai_graded=2, blank_graded=1, low_confidence=1, skipped_files=1, attempts_touched=2)
        with patch("Exams_Module.views_teacher.ai_grading.ai_grade_pending", return_value=outcome):
            response = self.client.post(url, follow=True)
        self.assertEqual(response.status_code, 200)
        content = response.content.decode("utf-8")
        self.assertIn("۳ پاسخ با هوش مصنوعی تصحیح شد", content)
        self.assertIn("اطمینان کم", content)
        self.assertIn("پاسخ فایلی", content)

    def test_ai_grade_view_reports_provider_error(self):
        exam, _, _ = self.essay_exam()
        self.client.force_login(self.teacher)
        url = reverse("exams:ai_grade", kwargs={"slug": exam.slug})
        outcome = GradeOutcome(error_code="unavailable", error_message="سرویس موقتاً در دسترس نیست")
        with patch("Exams_Module.views_teacher.ai_grading.ai_grade_pending", return_value=outcome):
            response = self.client.post(url, follow=True)
        self.assertContains(response, "سرویس موقتاً در دسترس نیست")

    def test_manage_page_shows_ai_button_and_review_panel(self):
        exam, essay, _ = self.essay_exam()
        make_attempt(exam, self.student, [(essay, "پاسخ من", {})])
        self.client.force_login(self.teacher)
        url = reverse("exams:manage", kwargs={"slug": exam.slug})
        response = self.client.get(url)
        self.assertContains(response, reverse("exams:ai_grade", kwargs={"slug": exam.slug}))
        self.assertContains(response, "تصحیح خودکار با هوش مصنوعی")
        self.assertNotContains(response, "بازبینی تصحیح هوش مصنوعی")
        answer = Answer.objects.get(question=essay)
        with patch(
            "AI_Module.client.chat_json",
            return_value=ai_result({"g": [{"i": answer.pk, "p": 4, "c": 55, "f": "نیاز به دقت بیشتر"}]}),
        ):
            self.client.post(reverse("exams:ai_grade", kwargs={"slug": exam.slug}))
        response = self.client.get(url)
        self.assertContains(response, "بازبینی تصحیح هوش مصنوعی")
        self.assertContains(response, "هوش مصنوعی")
        self.assertContains(response, "اطمینان کم")
        self.assertContains(response, "نیاز به دقت بیشتر")

    def test_result_page_uses_ai_feedback_label(self):
        exam, essay, _ = self.essay_exam()
        attempt = make_attempt(exam, self.student, [(essay, "پاسخ من", {})])
        answer = attempt.answers.get()
        with patch(
            "AI_Module.client.chat_json",
            return_value=ai_result({"g": [{"i": answer.pk, "p": 4, "c": 90, "f": "بازخورد هوشمند"}]}),
        ):
            ai_grade_pending(exam, self.teacher)
        self.client.force_login(self.student)
        response = self.client.get(reverse("attempts:result", kwargs={"pk": attempt.pk}))
        self.assertContains(response, "بازخورد هوش مصنوعی")
        self.assertContains(response, "بازخورد هوشمند")

    def test_ai_grades_never_touch_in_progress_attempts(self):
        exam, essay, _ = self.essay_exam()
        attempt = make_attempt(exam, self.student, [(essay, "در حال نوشتن", {})])
        attempt.status = Attempt.Status.IN_PROGRESS
        attempt.submitted_at = None
        attempt.save(update_fields=["status", "submitted_at"])
        with patch("AI_Module.client.chat_json") as chat:
            outcome = ai_grade_pending(exam, self.teacher)
        chat.assert_not_called()
        self.assertEqual(outcome.total_graded, 0)
        self.assertIsNone(attempt.answers.get().awarded_points)

    def test_certificate_is_revoked_if_regrade_drops_below_pass(self):
        exam, essay, _ = self.essay_exam()
        exam.pass_percent = 80
        exam.save(update_fields=["pass_percent"])
        attempt = make_attempt(
            exam,
            self.student,
            [(essay, "پاسخ", {"awarded_points": Decimal("7"), "is_correct": True, "graded_by": "auto"})],
            needs_review=False,
        )
        attempt.status = Attempt.Status.GRADED
        attempt.score = Decimal("7")
        attempt.save(update_fields=["status", "score"])
        Certificate.objects.create(student=self.student, exam=exam, attempt=attempt)
        self.assertTrue(attempt.passed)
        manual_grade(attempt.answers.get(), 1, "کاهش نمره")
        attempt.refresh_from_db()
        self.assertFalse(attempt.passed)
        self.assertFalse(Certificate.objects.filter(attempt=attempt).exists())
