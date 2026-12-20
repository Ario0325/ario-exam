# Code Review Standards & Process — Ario Exam

> Version 1.0 · 2026-12-16 · Owner: backend maintainers
> Applies to everything in the repository: `config/`, the seven `*_Module/` apps, `templates/`, `static/`, and `scripts/`.

---

## 1. Purpose and principles

Ario Exam is a free, local-first exam platform. A bug in grading, deadlines, or answer privacy is not a cosmetic defect — it damages trust in results. Code review exists to catch those defects before they ship, spread context across the team, and keep the codebase consistent as it grows.

Five principles guide every review:

1. **Correctness before elegance.** A clever solution that loses an answer or mis-scores a question is a blocker.
2. **Security and privacy by default.** Answer keys never reach students; role and ownership checks live on the server.
3. **Small, focused changes.** One concern per change; a review of 200 lines finds real bugs, a review of 2,000 lines finds typos.
4. **Tests are part of the change.** New behavior and bug fixes arrive with tests; existing tests are a safety net, not an obstacle.
5. **Leave the campsite cleaner.** Delete dead code, name things clearly, and update the docs touched by the change.

---

## 2. Definition of Done (DoD)

A change is ready to merge only when **all** of the following are true:

- [ ] `python scripts/code_review.py` ends with `Result: PASS` (this runs the Django check, migration check, unused-import scan, debug-leftover scan, orphan template/asset scan, module-size budget, Ruff when installed, and the full test suite).
- [ ] `python manage.py check` reports 0 issues and `python manage.py makemigrations --check --dry-run` reports no missing migrations.
- [ ] New behavior, bug fixes, and edge cases have tests (see §4.5).
- [ ] At least one reviewer approved; changes touching security, grading, data model, or migrations need two approvals.
- [ ] Documentation is updated when behavior, setup, URLs, environment variables, or architecture changes (`README.md`, `docs/`, `qa/README.md`).
- [ ] If `static/` changed, `python manage.py collectstatic --noinput` was run so `staticfiles/` stays in sync.
- [ ] No new third-party dependency or external service was introduced without an explicit decision recorded in the change description (the project is local-first; see `docs/ARCHITECTURE.md` §12).

---

## 3. Severity levels and merge rules

Every review comment starts with a severity tag so the author knows what is required:

| Tag | Meaning | Examples | Merge rule |
|---|---|---|---|
| **`[Blocker]`** | Must be fixed before merge | Wrong score/penalty logic; answer key leaks to a student; missing ownership check; failing tests; data loss; missing migration; secrets committed | Cannot merge |
| **`[Major]`** | Should be fixed in this change | N+1 query in a hot path; missing validation; inconsistent state machine; untested critical branch; breaking URL/form field | Fix before merge, or explicitly defer with a follow-up issue and reviewer agreement |
| **`[Minor]`** | Worth fixing, low risk | Unclear name; duplicated helper; missing docstring on a non-obvious service; dead branch | Fix here or create a follow-up task |
| **`[Nit]`** | Optional polish | Formatting preference; wording; alternative style | Author's discretion |
| **`[Question]`** | Reviewer wants to understand | "Why lock the attempt row instead of the exam?" | Author answers; may become a code comment |

**Approval rules**

- Default: **1 approval** from someone other than the author.
- **2 approvals** for: authentication/authorization, grading or scoring, autosave/submit paths, data-model or migration changes, dependency additions.
- The author resolves a thread only after pushing a fix or reaching explicit agreement with the reviewer.
- A material change after approval (new commit touching logic, not just typo fixes) requires re-review by the approver.

---

## 4. Reviewer checklist

Review in this order: **correctness → security → data/performance → structure → tests → style**. Style issues never block a change that is otherwise correct.

### 4.1 Correctness and data integrity

- Does the code do what the description claims, including failure paths?
- Transactions: is everything that must be atomic inside `transaction.atomic()`? Are side effects (notifications, files, email) outside or safe to repeat?
- Concurrency: can two requests race (double start, duplicate submit, parallel autosave, two tabs)? Is the operation idempotent?
- State machines: are transitions explicit and guarded (`in_progress → submitted → graded`; `expired` terminal)?
- Time: is the deadline checked on the server? Are timezone-aware datetimes used (`timezone.now()`), never naive `datetime.now()`?
- Edge cases: empty exam, unanswered questions, manual review pending, expired attempt, deleted/archived exam, private exam code gate.

### 4.2 Security and privacy

- Authorization on every view and object lookup: students only reach their own attempts; teachers only their own exams; role gate runs before ownership checks (403 before 404, as tested).
- **Answer keys and correct answers never appear in student-facing context, JSON, HTML, or JS.** Tests must cover any new payload that touches questions.
- Uploads: extension and size validated, image content verified, stored under unguessable names, downloads go through the ownership-checked view, never inline.
- CSRF on every POST; no secrets in code, logs, or templates; no `|safe` on user-controlled content.
- Error messages do not leak internals; user-facing messages are clear Persian.

### 4.3 Performance and scalability

- No N+1 queries: use `select_related` / `prefetch_related` / `annotate` in list and detail views; check query counts for new pages.
- Hot paths (autosave, submit, live feed, results): keep transactions short, batch writes (`bulk_create` / `bulk_update`), avoid loading whole tables.
- Autosave protocol: delta payloads with `client_seq`; keep full-snapshot compatibility (`client_seq` optional); do not regress write amplification.
- Pagination on any list that can grow (results, notifications, questions, review queue).
- Indexes: add a migration when filtering/ordering on new columns at scale; avoid functions on indexed columns in filters.
- No blocking network calls (email, external APIs) inside request transactions.

### 4.4 Structure and readability

- **Module boundaries:** `views` stay thin; domain logic lives in `services.py`, query composition in `selectors.py`, grading in `Questions_Module/grading.py`, access rules in `Exams_Module/access.py`.
- **Size budget:** logic modules stay under **700 lines** (checked by `scripts/code_review.py`; seed-data commands are exempt). When a view module grows, split it into a package by workflow — see `Attempts_Module/views/` and `Exams_Module/views_teacher/`.
- **Naming:** modules `snake_case`; view classes end in `View`; private helpers start with `_`; URL names are `app:action`.
- **Imports:** standard library → third-party → Django → local apps; no wildcard imports; no unused imports; no circular imports (use package `__init__.py` re-exports when splitting modules).
- **Errors:** raise `ValidationError` with a Persian message for user errors; chain exceptions (`raise ... from error`) when converting.
- **No dead code:** remove unused functions, properties, parameters, imports, templates, CSS, JS, and images in the same change that makes them obsolete.

### 4.5 Tests

- Every new behavior has a test; every bug fix has a regression test that fails before the fix.
- Tests assert **behavior** (status codes, persisted state, scores, notifications) rather than implementation details.
- Concurrency-sensitive logic (attempt start, autosave, submit) is tested for idempotency/replay where practical.
- Tests do not depend on wall-clock timing, random order, or external services; use `timezone.now()`-relative assertions with generous deltas.
- Security tests: answer-key non-leakage, role/ownership gates, upload validation, stale autosave/submit.

### 4.6 Templates, CSS and JavaScript (when touched)

- Preserve URL names, form field names, context variable names, `data-*` JS hooks, and ARIA attributes — scripts and tests depend on them.
- **No CDN**: fonts, icons, CSS and JS are local under `static/`.
- Use design tokens from `static/css/tokens.css`; no hard-coded colors outside tokens.
- Each CSS file keeps exactly one `@media (prefers-reduced-motion: reduce)` block; animations use `transform`/`opacity`.
- RTL and Persian copy: no letter-spacing on Persian text, mobile layout at 390px verified for layout changes.
- No `console.log` or `debugger` left in `static/js`.
- Every new static asset must be referenced from a template, script, or CSS file (the review gate flags orphans).

### 4.7 Migrations and data

- Never edit an applied migration; add a new one with a descriptive name.
- Data migrations are separate from schema migrations and safe to re-run.
- New fields have sensible defaults or are nullable; add indexes/constraints deliberately.
- Destructive operations (delete exam, drop column) need an explicit confirmation path and a backup note in the description.

---

## 5. Project-specific non-negotiables

| Area | Rule |
|---|---|
| Answer secrecy | Correct answers/keys never reach a student response; verify with a test when touching runner, practice, results or print views |
| Deadlines | Server validates `deadline_at` on every write; the client timer is display-only |
| Scoring | Any change to grading, negative marking, pass threshold or manual grading requires golden tests and two approvals |
| Autosave | `client_seq` + `revision` ordering is part of the protocol; full snapshots without `client_seq` must keep working |
| Rescue flow | Do not auto-expire attempts immediately at the deadline; teachers extend deadlines for connection drops (grace window in `expire_overdue_attempts`) |
| Local-first mode | No Redis/Celery/PostgreSQL/cloud dependency added locally without an explicit architecture decision; SQLite stays the default |
| Static assets | No CDN, no external fonts; run `collectstatic` after changing `static/` |
| Privacy | Uploaded answers are private: validated, stored under unguessable names, served only through the ownership-checked view |

---

## 6. Review process

```
1. Branch/change      → one concern per branch, named area/short-description (e.g. attempts/autosave-delta)
2. Author self-review → read your own diff against §4; run `python scripts/code_review.py`
3. Open review        → fill the description template (§9); link related docs/issues; attach screenshots for UI
4. Automated gate     → CI or the reviewer re-runs `python scripts/code_review.py` (must be PASS)
5. Reviewer pass      → correctness → security → performance → structure → tests → style; tag every comment
6. Author response    → fix or discuss every comment; push follow-up commits; re-request review
7. Approval & merge   → 1 approval (2 for sensitive areas); squash/merge with a clear message
8. After merge        → delete branch; open follow-up tasks for deferred `[Minor]`/`[Major]` items
```

**Service levels (best effort, small team)**

- First reviewer response within **1 working day**.
- Reviews are time-boxed to **60 minutes**; if a change cannot be reviewed in that window, it is too large — split it.
- A blocked review (waiting on author) older than 2 days gets a nudge in the team channel.

**Current repository state.** The project is hosted on GitHub (`Ario0325/ario-exam`, branch `main`). For solo changes, use the same steps as a checklist on a short-lived branch: run `python scripts/code_review.py`, write a short review note in `docs/` for significant changes, and open a pull request so the diff is recorded. Adding a CI job that runs `python scripts/code_review.py` on every pull request is a recommended follow-up.

---

## 7. Change size and description

- **Target:** ≤ 400 changed lines excluding tests and migrations. Split refactors from behavior changes — never mix a large rename with logic changes in one review.
- **Title:** `area: imperative summary` — e.g. `attempts: batch-grade submissions`, `exams: split teacher views into a package`, `docs: add code review standards`.
- **Description template:**

```markdown
## What
One-paragraph summary of the change.

## Why
Problem or requirement; link to design doc or issue.

## How
Key decisions, trade-offs, anything a reviewer should question.

## Testing
- [ ] `python scripts/code_review.py` → PASS
- [ ] Manual check (describe: URL, role, steps)
- [ ] Screenshots (UI changes, light + dark, 390px + 1440px)

## Risks / rollback
Migrations, data impact, feature flags, rollback plan.

## Checklist
- [ ] Tests added/updated
- [ ] Docs updated
- [ ] `collectstatic` run (if static changed)
- [ ] No dead code or debug leftovers left behind
```

---

## 8. Metrics and continuous improvement

Reviewed quarterly; the goal is learning, not policing.

| Metric | Target |
|---|---|
| Automated gate pass rate on first review request | ≥ 90% |
| Median time to first review response | ≤ 1 working day |
| Median change size (excluding tests/migrations) | ≤ 300 lines |
| Defects found after merge per month | trending down |
| Dead-code / lint findings in `code_review.py` | 0 |

If the same class of comment appears three times, fix the cause: add a rule to `scripts/code_review.py`, a Ruff rule in `pyproject.toml`, a test, or a line in this document.

---

## 9. Tooling

```bash
# Required gate (stdlib only; runs checks + static scans + the full test suite)
python scripts/code_review.py
python scripts/code_review.py --skip-tests   # quick pass while iterating
python scripts/code_review.py --strict       # warnings also fail

# Optional deeper tools
pip install -r requirements-dev.txt
ruff check .                 # project rules live in pyproject.toml
ruff check . --fix           # apply safe fixes (review the diff!)
vulture config Accounts_Module Attempts_Module Classes_Module Core_Module \
        Exams_Module Notifications_Module Questions_Module \
        --exclude "migrations,__pycache__,qa,backups,staticfiles,tests*.py,seed_*.py"
```

- `pyproject.toml` — Ruff rules (pyflakes, bugbear, pyupgrade, simplify, comprehensions, isort) and exclusions.
- `.editorconfig` — UTF-8, LF, trailing-whitespace trimming, 4-space Python / 2-space web files.
- `scripts/code_review.py` — project-specific checks: unused imports, debug leftovers (`print`, bare `except`, `console.log`, `debugger`), orphan templates/static assets, 700-line module budget, Django check/migrations, tests.
- `qa/` — isolated QA settings, SEO crawl and browser smoke/screenshot helpers (see `qa/README.md`); not part of the application runtime.

---

## 10. Quick reviewer card

1. Does it work? Read the tests first, then the logic.
2. Can it leak an answer key or another user's data?
3. Can two requests race, or can a retry duplicate a write?
4. Is the hot path still short (no I/O in locks, batched writes, no N+1)?
5. Is the structure standard (thin views, helpers in the right module, under 700 lines, no dead code)?
6. Are tests meaningful and passing?
7. Are URLs, form names, `data-*` hooks and RTL behaviour preserved?
8. Is the description clear about risk and rollback?
