# Security Audit — 2026-12-16

> Scope: the whole Django project in its current local-first mode — settings (`base`, `dev`, `prod`), authentication and password reset, role/ownership checks in every view, exam runner and autosave endpoints, file upload/download, CSV import/export, exam access codes and class codes, JSON endpoints, templates and client scripts, dependency versions and repository hygiene.
> Mode: local-first (SQLite, `DEBUG=False` checks via `config.settings.prod`, no public deployment). No external scanner was used; the review was code-driven plus the framework's own `check --deploy` and the project's regression suite.

---

## 1. Method

| Step | What was done |
|---|---|
| Settings review | Read `config/settings/{base,dev,prod}.py`, `.env.example`, `config/urls.py`, `config/views.py`; ran `manage.py check --deploy` under `config.settings.prod` (0 issues) and under `dev` (only expected local warnings) |
| Authorization walk-through | Every view in `Accounts_Module`, `Attempts_Module/views/*`, `Exams_Module/views_public.py`, `Exams_Module/views_teacher/*`, `Questions_Module`, `Classes_Module`, `Notifications_Module`, `Core_Module` checked for authentication, role, object ownership and IDOR |
| Input / output review | JSON endpoints, multipart uploads, CSV import/export, template autoescaping, `|safe`, `json_script`, `as_json_ld`, inline scripts, `innerHTML` usage in `static/js/*` |
| Transport / browser controls | CSRF tokens on every POST form (script scan of all 43 templates), `X-CSRFToken` on fetch calls, cookie flags, clickjacking, nosniff, referrer policy, open-redirect validation |
| Dependencies | Version check against PyPI; EOL status of Django 4.2 LTS; compatibility test of Django 5.2 LTS in an isolated virtualenv |
| Regression tests | Added 27 tests in `Core_Module/tests_security.py` pinning each fix |
| Verification | `python scripts/code_review.py` → PASS, **295 tests OK**, `manage.py check` clean, `makemigrations --check` clean, `check --deploy` (prod) clean |

---

## 2. Findings and fixes

| ID | Severity | Finding | Fix |
|---|---|---|---|
| SEC-01 | **High** | `Django==4.2.28`; Django 4.2 LTS reached end of extended support in April 2026, so the framework no longer receives security patches. The architecture doc already flagged this (F10) as deferred | Upgraded to **Django 5.2.20 LTS** (supported to April 2028) and pinned `Pillow==13.0.0` in `requirements.txt`. Verified in an isolated virtualenv first (295 tests, `check --deploy`, `makemigrations --check` all clean) and then in the project's Python environment. No code changes were needed for 5.2 |
| SEC-02 | **High** | **CSV formula injection** in the teacher's results export (`ExamResultsCSVView`): a student controls `full_name`, and a value such as `=HYPERLINK("http://evil","x")` becomes a live formula when the teacher opens the CSV in Excel/LibreOffice | `_csv_safe()` prefixes any text cell starting with `=`, `+`, `-`, `@`, tab or CR with an apostrophe; applied to name and e-mail cells |
| SEC-03 | Medium | **Private-exam access code** (6 characters) could be brute-forced with unlimited attempts, and the comparison was not constant-time | `ExamGateView` now limits wrong codes to 5 per IP per exam in a 10-minute window (HTTP 429 afterwards), compares with `secrets.compare_digest`, and clears the counter after a correct code. The limit is namespaced per exam so one exam cannot lock another |
| SEC-04 | Medium | **Class join code** (6 characters) could be brute-forced without limit, exposing class-only exams | `ClassJoinView` throttles failed join codes to 5 per IP per 10 minutes, shows a Persian "too many attempts" message and resets the counter on success |
| SEC-05 | Medium | **Upload extension whitelist was only teacher-supplied data**: `build_payload` accepted any string as an allowed extension (`html`, `svg`, `js`, …), and `AutosaveView._upload` trusted the stored payload. A crafted/legacy question could therefore store an active file type | `Questions_Module.payloads.UPLOAD_EXT_WHITELIST` (documents, images, audio/video, archives — no `html/svg/js/php/exe/...`) validated when the question is saved; `AutosaveView._upload` intersects the question's list with the whitelist at upload time, so old database rows are covered too. `max_size_mb` is clamped to 1..20 server-side |
| SEC-06 | Medium | **Password-reset throttling only counted unknown e-mail addresses**, so a real mailbox could be flooded with reset mails from one client; reset and login throttles also shared a key namespace | `ArioPasswordResetView` uses a dedicated `reset:<email>` namespace and records every valid request (known or unknown address), keyed by e-mail + IP. Unknown addresses still get the same silent redirect |
| SEC-07 | Medium | `config.settings.prod` only checked that `DJANGO_SECRET_KEY` was present, so copying `.env.example` verbatim (placeholder key) would start production with a publicly known secret | `prod.py` now rejects the placeholder, any `django-insecure-*` value and keys shorter than 50 characters |
| SEC-08 | Low | Malformed JSON caused **500 errors** instead of 400s: non-object bodies (`[1]`, `"x"`, `null`), wrongly typed `answers`/`flags`, non-numeric `question_id`/`exam_id`/`points`, non-string stems/topics, non-finite numbers (`NaN`, `Infinity`) in question payloads and manual grading | Strict `isinstance(dict)` checks in `AutosaveView`, `IntegrityEventView`, `PracticeCheckView`, `DraftSaveView`; safe integer helpers (`_int`/`_as_int`/`_points`) with clamping; `_clean_text` for text fields; `math.isfinite` guards in `payloads._float`, `csv_import._number`, `grading._as_float` and `ManualGradeView`; `save_answers` validates `answers`/`flags` types |
| SEC-09 | Low | Password-reset links stayed valid for Django's default 3 days | `PASSWORD_RESET_TIMEOUT = 3600` (1 hour) in `base.py` |

### Verified-good areas (no change required)

- **Authorization / IDOR**: teacher views scope by ownership (`_owned_exam`, `exam__teacher=request.user`), `_attempt_for_user` restricts results/report/certificate to the student or the exam's teacher, `AnswerFileView` checks owner/teacher/superuser, notifications and class actions filter by `recipient`/`teacher`, `PracticeView`/`PracticeCheckView` filter by `student=request.user`.
- **CSRF**: every POST form in all 43 templates contains `{% csrf_token %}`; JS fetch calls send `X-CSRFToken`; no `csrf_exempt` anywhere.
- **XSS**: no `|safe`, `autoescape off`, `eval`, `document.write` or inline event handlers in templates; JSON embedded with `json_script`; JSON-LD escapes `<`/`>`; builder/charts JS escape via `esc()`/`textContent`.
- **SQL**: ORM only; the single raw statement is `SELECT 1` in `/readyz/`.
- **Open redirects**: `next` targets validated with `url_has_allowed_host_and_scheme` (`ExamGateView`, `ClassJoinView`, `_redirect_back`, class join); logout is POST-only (GET just redirects home).
- **Secrets / repo**: no `.env` in the project, `.env` and `db.sqlite3` are in `.gitignore`; demo seed credentials are clearly local-only (see residual risks).
- **Browser controls**: `X_FRAME_OPTIONS=DENY`, `SECURE_CONTENT_TYPE_NOSNIFF=True`, `SECURE_REFERRER_POLICY=strict-origin-when-cross-origin`, `SESSION_COOKIE_HTTPONLY`, `SameSite=Lax`, and in `prod.py`: `SECURE_SSL_REDIRECT`, secure cookies, HSTS (1 year, subdomains, preload), `SECURE_PROXY_SSL_HEADER`.
- **Framework deploy check**: `manage.py check --deploy --settings=config.settings.prod` → 0 issues.

---

## 3. Residual risks and deliberate decisions

| Item | Status / recommendation |
|---|---|
| Self-registration can pick the teacher role | Product decision (the register page offers both roles). Teacher accounts can only see and manage their own exams/classes, so this is not a privilege escalation. If public registration opens, consider teacher approval or e-mail verification |
| Account deletion asks to type «حذف» but not for the password | CSRF-protected and the only session-bound action; adding a password prompt is optional hardening |
| Registration reveals whether an e-mail is already registered | Standard UX trade-off; password reset and login stay non-enumerating |
| Demo seed password (`ArioDemo1404!`) is hard-coded in `seed_demo.py` | Local demo data only; never run the seed command on a public deployment |
| Private answer uploads live under `MEDIA_ROOT/uploads/` | Raw `/media/uploads/` is blocked by Django in development only (`config/urls.py`); in production Django does not serve media at all. When going online, the web server must deny `/media/uploads/` (serve only `/media/avatars/` and `/static/`) or move uploads to a private storage backend |
| No Content-Security-Policy header | Django 4.2/5.2 has no built-in CSP and the templates use inline `style` attributes and JSON-LD `<script>` blocks; add `django-csp` with a tested policy when the UI stabilises |
| `LoginAttempt` table grows without pruning | Add a periodic cleanup (e.g. delete rows older than a day in the `expire_attempts`/cron job) when the project moves beyond local use |
| Login throttle is per e-mail + IP, not per IP globally | Adequate locally; add an IP-wide limit at the reverse proxy or Redis when public |

---

## 4. Files changed

- `requirements.txt` — `Django==5.2.20`, `Pillow==13.0.0`
- `config/settings/prod.py` — secret-key strength guard
- `config/settings/base.py` — `PASSWORD_RESET_TIMEOUT = 3600`
- `Exams_Module/views_public.py` — gate rate limit, `secrets.compare_digest`
- `Exams_Module/views_teacher/exam_manage.py` — `_csv_safe` for CSV export; finite-number check in manual grading
- `Exams_Module/views_teacher/builder.py`, `Exams_Module/views_teacher/common.py` — strict JSON shapes, `_clean_text`, safe integer parsing
- `Questions_Module/payloads.py` — `UPLOAD_EXT_WHITELIST`, strict `_text`, `_int`, finite `_float`, clamped `max_length`/`min_words`/`max_size_mb`
- `Questions_Module/csv_import.py`, `Questions_Module/grading.py` — finite-number guards
- `Questions_Module/views.py` — safe `points`/text parsing in `TemplateSaveView`
- `Attempts_Module/views/runner.py` — object-payload checks, upload question-id parsing, whitelist intersection
- `Attempts_Module/views/practice.py`, `Attempts_Module/services.py` — payload/dict validation
- `Classes_Module/views.py` — join-code throttle, safe exam-id parsing in `ClassAssignExamView`
- `Accounts_Module/views.py` — password-reset throttle namespace and recording
- `Core_Module/tests_security.py` — 27 new regression tests (295 total)

---

## 5. Verification

```
python manage.py check                                   → 0 issues
python manage.py makemigrations --check --dry-run        → No changes detected
python scripts/code_review.py                            → PASS (0 errors, 0 warnings) — 295 tests OK
DJANGO_SECRET_KEY=… DJANGO_ALLOWED_HOSTS=… \
  python manage.py check --deploy --settings=config.settings.prod → 0 issues
```

Django 5.2.20 compatibility was first validated in a throwaway virtualenv (`Django 5.2.20 + Pillow 13.0.0 + jdatetime 5.2.0`, full suite 295 tests OK), then the project's Python environment was upgraded from Django 4.2.28 to 5.2.20.

---

## 6. Follow-ups before going online

1. Keep the web server from serving `/media/uploads/` (private answer files) — only `/media/avatars/` and `/static/` should be public.
2. Set a long random `DJANGO_SECRET_KEY` (the guard rejects placeholders), `DJANGO_DEBUG=0`, real `DJANGO_ALLOWED_HOSTS` / `DJANGO_CSRF_TRUSTED_ORIGINS` and `ARIO_SITE_URL`.
3. Replace the console e-mail backend with SMTP so password-reset throttling and delivery behave as designed.
4. Do not run `seed_demo` on the public database.
5. Add a CSP, a periodic `LoginAttempt` cleanup and an IP-wide login limit at the proxy.
