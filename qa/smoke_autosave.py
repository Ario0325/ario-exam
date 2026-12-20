"""Browser smoke test for autosave v2 (delta payload + client_seq)."""
import json
import os
import sys
import time
import urllib.request

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "qa.settings")
os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"] = "true"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import django  # noqa: E402

django.setup()

from playwright.sync_api import sync_playwright  # noqa: E402

from Accounts_Module.models import User  # noqa: E402
from Attempts_Module.models import Answer, Attempt  # noqa: E402
from Attempts_Module.services import start_attempt  # noqa: E402
from Exams_Module.access import exam_access  # noqa: E402
from Exams_Module.models import Exam  # noqa: E402

B = "http://127.0.0.1:8010"
EMAIL = "smoke.autosave@test.local"
PASSWORD = "SmokeTest1404!"

for _ in range(40):
    try:
        urllib.request.urlopen(B + "/healthz/", timeout=1)
        break
    except Exception:
        time.sleep(0.25)

student, _ = User.objects.get_or_create(
    email=EMAIL,
    defaults={"full_name": "اسموک تست", "role": User.Role.STUDENT},
)
student.set_password(PASSWORD)
student.save()

from types import SimpleNamespace  # noqa: E402

fake_request = SimpleNamespace(user=student, session={})
exam = None
for candidate in Exam.objects.filter(
    status=Exam.Status.PUBLISHED, is_archived=False
).order_by("id"):
    if not candidate.is_open:
        continue
    allowed, _reason = exam_access(fake_request, candidate)
    if not allowed:
        continue
    if candidate.questions.filter(type__in=["single", "truefalse"]).count() >= 1:
        exam = candidate
        break
assert exam is not None, "no accessible open exam"

attempt = start_attempt(student, exam)
attempt.answers.all().delete()
print("exam:", exam.slug, "| attempt:", attempt.pk)

captured = []
errors = []
with sync_playwright() as p:
    browser = p.chromium.launch()
    ctx = browser.new_context(
        viewport={"width": 1366, "height": 900}, locale="fa-IR", reduced_motion="reduce"
    )
    page = ctx.new_page()
    page.on("pageerror", lambda e: errors.append("pageerror: " + str(e)))
    page.on(
        "console",
        lambda m: errors.append("console: " + m.text) if m.type == "error" else None,
    )

    def on_response(resp):
        if "/autosave/" in resp.url and resp.request.method == "POST":
            try:
                payload = json.loads(resp.request.post_data or "{}")
            except Exception:
                payload = {"_raw": resp.request.post_data}
            try:
                body = resp.json()
            except Exception:
                body = {"_status": resp.status}
            captured.append({"payload": payload, "response": body, "status": resp.status})

    page.on("response", on_response)

    page.goto(B + "/login/")
    page.fill('input[name="email"]', EMAIL)
    page.fill('input[name="password"]', PASSWORD)
    page.click('button[type="submit"]')
    page.wait_for_load_state("networkidle")
    page.goto(B + f"/exams/{exam.slug}/take/", wait_until="networkidle")
    page.wait_for_selector("[data-question]")
    page.wait_for_timeout(400)

    cards = page.query_selector_all("[data-question]")
    first_qid = cards[0].get_attribute("data-qid")
    first_type = cards[0].get_attribute("data-qtype")
    print("cards:", len(cards), "| first:", first_qid, first_type)

    # 1) answer the visible question -> one delta save
    label = page.locator("[data-question]:not([hidden]) .choice").first
    label.click()
    page.wait_for_timeout(1500)

    # 2) toggle the flag on the same question -> flag-only delta
    page.locator("[data-question]:not([hidden]) [data-flag]").first.click()
    page.wait_for_timeout(1500)

    # 3) navigate to another question via the palette and answer it
    palette = page.locator(".palette-btn")
    if palette.count() > 1:
        palette.nth(1).click()
        page.wait_for_timeout(350)
        second_card = page.locator("[data-question]:not([hidden])").first
        second_qid = second_card.get_attribute("data-qid")
        second_type = second_card.get_attribute("data-qtype")
        print("second:", second_qid, second_type)
        if second_type in ("single", "truefalse"):
            second_card.locator(".choice").first.click()
            page.wait_for_timeout(1500)

    browser.close()

print("errors:", errors)
print("autosave requests:", len(captured))
for index, item in enumerate(captured):
    payload = item["payload"]
    print(
        f"#{index + 1} status={item['status']} seq={'client_seq' in payload} "
        f"answers={list((payload.get('answers') or {}).keys())} "
        f"flags={list((payload.get('flags') or {}).keys())} "
        f"resp_saved={item['response'].get('saved')} rev={item['response'].get('revision')}"
    )

assert not errors, errors
assert len(captured) >= 2, "expected at least two autosave requests"
first_payload = captured[0]["payload"]
assert "client_seq" in first_payload, "client_seq missing"
assert list(first_payload["answers"].keys()) == [first_qid], first_payload
assert len(cards) > 1 and len(first_payload["answers"]) == 1, "payload is not a delta"
assert first_payload["flags"] == {}, first_payload
assert captured[0]["status"] == 200 and captured[0]["response"]["ok"] is True

flag_payload = captured[1]["payload"]
assert flag_payload["answers"] == {}, flag_payload
assert list(flag_payload["flags"].keys()) == [first_qid], flag_payload

attempt.refresh_from_db()
answers = {str(a.question_id): a for a in Answer.objects.filter(attempt=attempt)}
print("db revision:", attempt.revision, "last_seq:", attempt.last_client_seq)
assert attempt.revision >= 2
assert first_qid in answers and answers[first_qid].flagged is True
assert answers[first_qid].response, "answer not persisted"
print("SMOKE OK")
