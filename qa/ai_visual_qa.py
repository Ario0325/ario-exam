"""Browser visual QA for the AI studio and AI-grading panels (isolated QA DB).

Usage:  DJANGO_SETTINGS_MODULE=qa.settings python qa/ai_visual_qa.py [base_url]

Seeds one published exam + one submitted attempt (one essay pending), drives
the real UI with Playwright (live API for generation and grading), saves
screenshots under ``qa/screenshots/`` and prints a console/overflow report.
All seeded rows are removed again at the end.
"""
import os
import sys
import time
import urllib.request
import uuid

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "qa.settings")
os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"] = "true"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import django  # noqa: E402

django.setup()

from django.utils import timezone  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

from Accounts_Module.models import User  # noqa: E402
from AI_Module.models import AIUsageLog  # noqa: E402
from AI_Module.normalize import normalize_question  # noqa: E402
from Attempts_Module.services import (  # noqa: E402
    save_answers,
    start_attempt,
    submit_attempt,
)
from Exams_Module.models import Exam  # noqa: E402
from Questions_Module.models import Question  # noqa: E402
from Questions_Module.payloads import build_payload  # noqa: E402

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8013"
EMAIL = "ai.live.teacher@qa.local"
PASSWORD = "LiveTest1404!"
OUT_DIR = os.path.join(ROOT, "qa", "screenshots")

PROMPT = "آزمون کوتاهی از مبحث مشتق برای دانشجویان کارشناسی طراحی کن."

OVERFLOW_JS = """() => {
  const vw = window.innerWidth;
  const bad = [];
  document.querySelectorAll('body *').forEach((el) => {
    const r = el.getBoundingClientRect();
    if (r.width > 0 && r.height > 0 && r.right > vw + 1) {
      let cls = el.className;
      if (cls && typeof cls === 'object') cls = cls.baseVal || '';
      bad.push(el.tagName.toLowerCase() + '.' + String(cls).split(' ')[0] + ' right=' + Math.round(r.right));
    }
  });
  return {
    scrollWidth: document.documentElement.scrollWidth,
    innerWidth: vw,
    offenders: bad.slice(0, 6),
  };
}"""


def seed():
    teacher, _ = User.objects.get_or_create(
        email=EMAIL,
        defaults={"full_name": "معلم هوش مصنوعی", "role": User.Role.TEACHER},
    )
    teacher.set_password(PASSWORD)
    teacher.role = User.Role.TEACHER
    teacher.is_active = True
    teacher.save()

    student, _ = User.objects.get_or_create(
        email="ai.live.student@qa.local",
        defaults={"full_name": "دانشجوی هوش مصنوعی", "role": User.Role.STUDENT},
    )
    student.set_password(PASSWORD)
    student.role = User.Role.STUDENT
    student.is_active = True
    student.save()

    cleanup(teacher)

    exam = Exam.objects.create(
        teacher=teacher,
        title="QA بصری — آزمون مشتق",
        slug="",
        description="آزمون نمونه برای بررسی بصری تصحیح هوش مصنوعی",
        status=Exam.Status.PUBLISHED,
        published_at=timezone.now(),
        duration_minutes=60,
        show_answers=True,
    )

    raws = [
        {
            "t": "single",
            "s": "مشتق تابع x² کدام است؟",
            "k": "مشتق",
            "p": 2,
            "o": ["x", "2x", "x²", "2"],
            "c": [2],
            "e": "قاعده توان: مشتق x² برابر 2x است.",
        },
        {
            "t": "truefalse",
            "s": "هر تابع پیوسته در همه‌ی نقاط مشتق‌پذیر است.",
            "k": "پیوستگی",
            "p": 2,
            "a": False,
            "e": "تابع قدر مطلق در صفر پیوسته است اما مشتق‌پذیر نیست.",
        },
        {
            "t": "short",
            "s": "مشتق تابع ثابت برابر چند است؟",
            "k": "مشتق",
            "p": 2,
            "ac": ["0", "صفر"],
            "e": "مشتق عدد ثابت صفر است.",
        },
        {
            "t": "essay",
            "s": "مفهوم مشتق را با یک مثال کاربردی توضیح دهید.",
            "k": "کاربرد مشتق",
            "p": 4,
            "g": "تعریف مشتق به‌عنوان نرخ تغییر لحظه‌ای و ذکر یک مثال مانند سرعت لحظه‌ای یا شیب خط مماس",
            "mw": 15,
            "e": "مشتق نرخ تغییر لحظه‌ای است؛ مثلاً سرعت لحظه‌ای خودرو مشتق مکان نسبت به زمان است.",
        },
    ]
    questions = []
    for position, raw in enumerate(raws, start=1):
        data = normalize_question(raw)
        payload, key = build_payload(data)
        questions.append(
            Question.objects.create(
                exam=exam,
                client_id=uuid.uuid4().hex,
                type=data["type"],
                stem=data["stem"],
                topic=data.get("topic", ""),
                points=data["points"],
                position=position,
                payload=payload,
                answer_key=key,
                explanation=data.get("explanation", ""),
            )
        )
    single, truefalse, short, essay = questions
    attempt = start_attempt(student, exam)
    save_answers(
        attempt,
        {
            str(single.id): single.answer_key["correct_id"],
            str(truefalse.id): "false",
            str(short.id): "صفر",
            str(essay.id): (
                "مشتق نرخ تغییر لحظه‌ای یک کمیت نسبت به کمیت دیگر است؛ مثلاً "
                "سرعت لحظه‌ای خودرو در هر لحظه برابر مشتق مکان نسبت به زمان است."
            ),
        },
    )
    attempt = submit_attempt(attempt)
    attempt.refresh_from_db()
    print(f"seeded exam={exam.slug} attempt={attempt.id} status={attempt.status}")
    return teacher, exam, attempt


def cleanup(teacher=None):
    teacher = teacher or User.objects.filter(email=EMAIL).first()
    if not teacher:
        return
    Exam.objects.filter(teacher=teacher).delete()
    AIUsageLog.objects.filter(teacher=teacher).delete()


class Report:
    def __init__(self):
        self.rows = []
        self.errors = []

    def attach(self, page, label):
        page.on("console", lambda m: m.type == "error" and self.errors.append(f"[{label}] console: {m.text[:200]}"))
        page.on("pageerror", lambda e: self.errors.append(f"[{label}] pageerror: {str(e)[:200]}"))
        page.on(
            "response",
            lambda r: r.status >= 400 and "/favicon" not in r.url and self.errors.append(
                f"[{label}] HTTP {r.status} {r.url[:140]}"
            ),
        )

    def measure(self, page, label):
        data = page.evaluate(OVERFLOW_JS)
        overflow = data["scrollWidth"] > data["innerWidth"] + 1
        self.rows.append((label, data["scrollWidth"], data["innerWidth"], overflow, data["offenders"]))
        print(f"  measure {label}: scrollWidth={data['scrollWidth']} innerWidth={data['innerWidth']}"
              f" overflow={overflow} {data['offenders'] or ''}")

    def shot(self, page, name, full=True):
        path = os.path.join(OUT_DIR, name)
        page.screenshot(path=path, full_page=full)
        print("  saved", os.path.relpath(path, ROOT))


def new_context(browser, width, height, dark):
    ctx = browser.new_context(
        viewport={"width": width, "height": height},
        locale="fa-IR",
        reduced_motion="reduce",
        color_scheme="dark" if dark else "light",
    )
    ctx.add_init_script(
        "try{localStorage.setItem('ario-theme','%s')}catch(e){}" % ("dark" if dark else "light")
    )
    return ctx


def open_results_tab(page):
    tab = page.locator("#tab-results")
    if tab.count() and tab.get_attribute("aria-selected") != "true":
        tab.click()
        page.wait_for_timeout(250)


def login(page):
    page.goto(BASE + "/login/", wait_until="networkidle")
    page.fill('input[name="email"]', EMAIL)
    page.fill('input[name="password"]', PASSWORD)
    page.click('button[type="submit"]')
    page.wait_for_load_state("networkidle")
    assert "/login/" not in page.url, f"login failed: {page.url}"


def run(teacher, exam, attempt):
    os.makedirs(OUT_DIR, exist_ok=True)
    report = Report()
    manage_url = f"{BASE}/teacher/exams/{exam.slug}/manage/"
    with sync_playwright() as p:
        browser = p.chromium.launch()

        # 1) Studio: desktop light / dark / mobile light
        for width, height, dark, name in [
            (1440, 900, False, "ai_studio_light_1440.png"),
            (1440, 900, True, "ai_studio_dark_1440.png"),
            (390, 844, False, "ai_studio_light_390.png"),
        ]:
            ctx = new_context(browser, width, height, dark)
            page = ctx.new_page()
            page.on("dialog", lambda d: d.accept())
            report.attach(page, name)
            login(page)
            page.goto(BASE + "/teacher/ai/", wait_until="networkidle")
            page.wait_for_timeout(300)
            report.measure(page, name)
            report.shot(page, name)
            ctx.close()

        # 2) Studio: generate (live API) -> preview -> create draft
        ctx = new_context(browser, 1440, 900, False)
        page = ctx.new_page()
        page.on("dialog", lambda d: d.accept())
        report.attach(page, "flow")
        login(page)
        page.goto(BASE + "/teacher/ai/", wait_until="networkidle")
        page.fill("#aiPrompt", PROMPT)
        page.select_option("#aiCount", "3")
        for value in ("single", "truefalse", "short", "essay", "multi", "fill", "numeric", "matching", "ordering"):
            box = page.locator(f'input[name="types"][value="{value}"]')
            if box.count():
                wanted = value in {"single", "short", "essay"}
                if box.is_checked() != wanted:
                    box.set_checked(wanted, force=True)
        started = time.time()
        page.click('form.ai-form button[type="submit"]')
        page.wait_for_selector(".ai-qcard", timeout=120000)
        page.wait_for_load_state("networkidle")
        print(f"  generation took {time.time() - started:.1f}s; cards={page.locator('.ai-qcard').count()}")
        page.wait_for_timeout(300)
        report.measure(page, "ai_preview_light_1440")
        report.shot(page, "ai_preview_light_1440.png")

        # selection counter interaction
        counter = page.locator("[data-ai-selected-count]")
        before = counter.inner_text()
        page.locator("[data-ai-item]").first.set_checked(False, force=True)
        page.wait_for_timeout(150)
        after = counter.inner_text()
        print(f"  selection counter: '{before}' -> '{after}'")
        page.locator("[data-ai-item]").first.set_checked(True, force=True)
        page.wait_for_timeout(150)

        with page.expect_navigation(timeout=60000):
            page.click("[data-ai-create-submit]")
        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(300)
        print("  after create:", page.url)
        report.measure(page, "ai_builder_created_1440")
        report.shot(page, "ai_builder_created_1440.png")
        created = Exam.objects.filter(teacher=teacher).exclude(pk=exam.pk).first()
        print("  created draft:", created and (created.slug, created.questions.count(), created.status))
        ctx.close()

        # preview in dark + mobile (re-open preview from the created exam studio? simpler: skip)
        # 3) Manage page: before grading -> click AI grade -> after
        ctx = new_context(browser, 1440, 900, False)
        page = ctx.new_page()
        page.on("dialog", lambda d: d.accept())
        report.attach(page, "manage")
        login(page)
        page.goto(manage_url, wait_until="networkidle")
        open_results_tab(page)
        report.measure(page, "ai_manage_before_1440")
        report.shot(page, "ai_manage_before_1440.png")
        button = page.locator('form[action*="/ai-grade/"] button[type="submit"]')
        print("  ai-grade buttons:", button.count())
        started = time.time()
        with page.expect_navigation(timeout=120000):
            button.first.click()
        page.wait_for_load_state("networkidle")
        print(f"  AI grading took {time.time() - started:.1f}s")
        open_results_tab(page)
        page.wait_for_timeout(300)
        report.measure(page, "ai_manage_after_light_1440")
        report.shot(page, "ai_manage_after_light_1440.png")
        body = page.inner_text("body")
        for needle in ("بازبینی تصحیح هوش مصنوعی", "بازخورد هوش مصنوعی", "هوش مصنوعی"):
            print(f"  manage contains '{needle}':", needle in body)
        ctx.close()

        for width, height, dark, name in [
            (1440, 900, True, "ai_manage_after_dark_1440.png"),
            (390, 844, False, "ai_manage_after_light_390.png"),
        ]:
            ctx = new_context(browser, width, height, dark)
            page = ctx.new_page()
            page.on("dialog", lambda d: d.accept())
            report.attach(page, name)
            login(page)
            page.goto(manage_url, wait_until="networkidle")
            open_results_tab(page)
            page.wait_for_timeout(300)
            report.measure(page, name)
            report.shot(page, name)
            ctx.close()

        browser.close()

    print("\n== overflow summary ==")
    for label, sw, iw, overflow, offenders in report.rows:
        print(f"{'OVERFLOW' if overflow else 'ok      '} {label}: {sw}/{iw} {offenders or ''}")
    print("\n== console/network errors ==")
    if report.errors:
        for line in report.errors:
            print(" ", line)
    else:
        print("  none")


def main():
    for _ in range(40):
        try:
            urllib.request.urlopen(BASE + "/healthz/", timeout=1)
            break
        except Exception:
            time.sleep(0.25)
    else:
        print("server not reachable:", BASE)
        return 1
    teacher, exam, attempt = seed()
    try:
        run(teacher, exam, attempt)
    finally:
        cleanup(teacher)
        print("cleaned QA rows")
    return 0


if __name__ == "__main__":
    sys.exit(main())
