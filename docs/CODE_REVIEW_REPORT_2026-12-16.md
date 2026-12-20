# Code Review Report — 2026-12-16

> Companion to `docs/CODE_REVIEW.md` (standards and process).
> Scope: the whole application codebase — `config/`, seven `*_Module/` apps, `templates/`, `static/` — plus the new review tooling.
> Mode: local-first (SQLite, no external services), as decided in `docs/ARCHITECTURE.md` §12.

---

## 1. Method

| Step | Tool | What it covered |
|---|---|---|
| Static lint | Ruff 0.17.7 (temporary install in a scratch venv, not shipped) | pyflakes (unused imports/variables, undefined names, duplicate keys), bugbear, pyupgrade, simplify, comprehensions, import order |
| Dead-code scan | Vulture 2.16 + custom AST reference analysis | Unreferenced functions, methods, properties, module-level constants, orphan modules |
| Asset/template scan | Custom script (now built into `scripts/code_review.py`) | Templates not referenced by views/includes/JS; static assets not referenced by templates/CSS/JS/Python |
| Structure review | Manual + line-count inventory | Module boundaries, module size, naming, import cycles, duplicated helpers |
| Behaviour safety net | Django checks + 243 tests | `manage.py check`, `makemigrations --check`, full test suite, Playwright smoke for autosave |

The repository has no Git history yet, so the audit was performed on the working tree; the two split source files were backed up to `backups/code_review_20261216/` before refactoring.

---

## 2. Summary

| Metric | Before | After |
|---|---|---|
| Ruff findings (broad rule set) | 30 | **0** (project rules in `pyproject.toml`) |
| Largest logic module | 1,346 lines (`Exams_Module/views_teacher.py`) | 671 lines (`exam_manage.py`, inside a package) |
| Second largest | 1,243 lines (`Attempts_Module/views.py`) | 419 lines (`results.py`, inside a package) |
| Unused functions / properties / parameters | 4 | 0 |
| Unused imports / variables | 8 | 0 |
| Duplicate dictionary keys | 7 exact duplicates | 0 |
| Dead files / assets | 9 files (2 QA/code files, 7 static assets) | 0 |
| Orphan templates / static assets | 5 assets | 0 |
| Tests | 243 | **243 (all pass)** |
| Automated gate | none | `scripts/code_review.py` |

No behavior change was intended outside the cleanups listed below; the full suite, `manage.py check`, and a browser smoke test confirm it.

---

## 3. Findings and resolutions

### 3.1 Correctness / latent bugs

| ID | Severity | Finding | Location | Resolution |
|---|---|---|---|---|
| CR-01 | Major | `TYPE_ALIASES` contained **7 exact duplicate keys** (identical Unicode code points), meaning several aliases were silently overwritten by later duplicates and the table was hard to maintain | `Questions_Module/csv_import.py` | Removed the duplicate entries (first occurrence kept, behavior unchanged); verified with `F601` clean |
| CR-02 | Minor | Exceptions raised inside `except` blocks without chaining, hiding the original cause | `Accounts_Module/forms.py`, `Questions_Module/payloads.py`, `Questions_Module/csv_import.py`, `Exams_Module/views_teacher.py` | Added `raise ... from error` |
| CR-03 | Minor | `zip()` calls without `strict=`; a future length mismatch would silently truncate | `Core_Module/templatetags/ario.py`, `Questions_Module/grading.py`, `Exams_Module/views_teacher.py` | Added `strict=False`, preserving the current truncation semantics explicitly |

### 3.2 Dead code removed

| ID | Severity | Dead item | Location | Evidence it was unused |
|---|---|---|---|---|
| CR-04 | Minor | `has_code_access()` helper | `Exams_Module/access.py` | No references in code, templates, JS or tests; `exam_access()` covers the flow |
| CR-05 | Minor | `Attempt.is_expired` and `Attempt.duration_seconds` properties | `Attempts_Module/models.py` | Zero references; duration is computed in views/selectors where needed |
| CR-06 | Minor | `grader` parameter of `manual_grade()` | `Attempts_Module/services.py` | Never read inside the function; removed from the signature and its 6 call sites (view + tests) |
| CR-07 | Minor | Unused imports and variables | `Attempts_Module/tests_features.py`, `Exams_Module/tests_features.py` (`timedelta`, `timezone`), `Attempts_Module/views.py` (`key`), `Exams_Module/printers.py` (`key`), `Core_Module/management/commands/seed_demo.py` (`english_exam`, `wrong_extra`) | Ruff F401 / F841 / B007 |
| CR-08 | Minor | `Core_Module/browser_tests.js` — an unreferenced one-off QA snippet living in an application package | `Core_Module/` | No reference anywhere; QA artefacts belong under `qa/` |
| CR-09 | Minor | `seed_test_data.py` management command (510 lines) | `Core_Module/management/commands/` | Not documented in README, not referenced by current `qa/` scripts, tests, or code; `seed_demo` is the documented seeder |
| CR-10 | Minor | Unused front-end assets: `static/js/landing.js`, legacy `static/img/cobalt/` (3 images), `static/img/og.jpg`, `static/img/art/empty-notifications.webp`, `static/img/art/empty-results.webp` | `static/` | Zero references in templates, Python, CSS or JS; landing tabs are handled generically by `app.js` (`[data-tabs]`) and OG image uses `img/art/og-cover.jpg` |

After removing the assets, `collectstatic --clear --noinput` was run so `staticfiles/` no longer carries stale copies.

### 3.3 Structure and consistency

| ID | Severity | Finding | Resolution |
|---|---|---|---|
| CR-11 | Major | Two view modules had grown into monoliths — `Attempts_Module/views.py` (1,243 lines, 14 views + 17 helpers) and `Exams_Module/views_teacher.py` (1,346 lines, 18 views + 15 helpers) | Split into workflow packages while keeping the public import surface identical (see §4) |
| CR-12 | Minor | Redundant comprehensions, percent/`.format()` strings, unnecessary `encode("utf-8")` | Rewritten (`sum(...)`, `list(...)`, `dict.fromkeys`, f-strings, `.encode()`) |
| CR-13 | Minor | Import order inconsistent across modules | Sorted with Ruff `I` rules; first-party modules declared in `pyproject.toml` |
| CR-14 | Info | No automated quality gate, no written review standard | Added `docs/CODE_REVIEW.md`, `scripts/code_review.py`, `pyproject.toml`, `.editorconfig`, `requirements-dev.txt` |

### 3.4 Reviewed and intentionally kept

| Item | Why it stays |
|---|---|
| `config/views.py: handler404 / handler500` | Referenced by name from `config/urls.py`; Vulture cannot see string-based handler wiring |
| `Core_Module/templatetags/ario.py: fa_num`, `query_replace`, `page_window`, `as_json_ld` | Used by templates as filters/tags (Vulture only scans Python) |
| `Accounts_Module/models.py: get_full_name / get_short_name` | Standard Django user-model API; used by admin and framework conventions |
| `Exams_Module/models.py: extra_attempts_for` | Called internally by `attempts_limit_for` in the same module |
| `Exam.extra_attempts_for` / admin classes / Django hooks | Framework entry points; false positives in dead-code scans |
| `Core_Module/management/commands/seed_demo.py` (908 lines) | Documented demo seeder; exempt from the 700-line logic-module budget as data/seed code |
| `qa/`, `backups/` | QA tooling and local backups — not application code (the old `_qa/` history, `skill/` and `design/art_src/` sources were removed in the 2026-12-16 structure cleanup, see `docs/PROJECT_STRUCTURE.md`) |
| `Django 4.2` | Upgrade to a supported LTS is deferred with the online phase (documented in the architecture doc §12.3) |

---

## 4. View module refactor

Both former modules are now packages with focused submodules. Each package `__init__.py` re-exports every name that existed before, so `urls.py`, tests (`from . import views`, `from .views import _upload_limit`), and any `views.<View>` access keep working unchanged.

### `Attempts_Module/views/` — from 1 file (1,243 lines) to 6 files

| File | Lines | Responsibility |
|---|---|---|
| `__init__.py` | 97 | Stable public surface (`__all__`) |
| `common.py` | 328 | Shared helpers: answer/correct text, question view model, review builder, type metadata, stats, certificate code normalisation, ownership lookup |
| `dashboard.py` | 23 | `StudentDashboardView` |
| `runner.py` | 299 | `TakeExamView`, `AutosaveView`, `AnswerFileView`, `SubmitAttemptView`, `IntegrityEventView`, upload validation helpers |
| `results.py` | 419 | `ResultsListView`, `ResultView`, `ReportCardView`, `CertificateView`, `VerifyView` |
| `practice.py` | 241 | `PracticeStartView`, `PracticeView`, `PracticeCheckView`, practice helpers |

### `Exams_Module/views_teacher/` — from 1 file (1,346 lines) to 5 files

| File | Lines | Responsibility |
|---|---|---|
| `__init__.py` | 97 | Stable public surface (`__all__`) |
| `common.py` | 232 | Jalali/date helpers, access-code cleaning, draft signatures, planned-question builder, exam payload, redirect helper |
| `dashboard.py` | 28 | `TeacherDashboardView` |
| `builder.py` | 490 | Builder, draft autosave, publish, duplicate, archive, restore, delete |
| `exam_manage.py` | 671 | Exam management, CSV export, live feed, manual grading, extra attempts, deadline extension, print, class assign/remove |

---

## 5. Verification evidence

| Check | Result |
|---|---|
| `python manage.py check` | System check identified no issues (0 silenced) |
| `python manage.py makemigrations --check --dry-run` | No changes detected |
| `ruff check .` (project `pyproject.toml`) | All checks passed |
| `python scripts/code_review.py --skip-tests` | PASS — 0 errors, 0 warnings (96 Python files, 43 templates, 42 assets) |
| `python manage.py test` | **Ran 243 tests — OK** |
| `python manage.py collectstatic --noinput` | Static files synced after asset removal |
| Browser smoke (`qa/smoke_autosave.py`, from previous step) | Autosave delta + flag-only requests confirmed; no console errors |

The code-review gate now guards every item above automatically; details are in `docs/CODE_REVIEW.md`.

---

## 6. Recommended follow-ups (not blocking)

1. **Initialise Git + CI.** Add a workflow that runs `python scripts/code_review.py` on every pull request (it is stdlib-only, so CI needs no extra setup beyond Python and project dependencies).
2. **Adopt Ruff formatting gradually.** `ruff format --check .` is not yet enforced; introducing it as one dedicated formatting-only change avoids mixing style churn with logic changes.
3. **JavaScript lint.** When Node tooling is formalised, add ESLint for `static/js/` (the review gate already blocks `console.log` / `debugger`).
4. **Keep the budget.** `exam_manage.py` (671 lines) is close to the 700-line budget; the next feature added there should move into its own submodule (e.g. `grading.py` or `class_assign.py`).
5. **Django LTS upgrade** before any public exposure — tracked in `docs/ARCHITECTURE.md` §12.3.
