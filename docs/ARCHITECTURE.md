# Ario Exam — Backend Architecture Refactor

> Version 1.1 · 2026-12-16 · Status: Revised for local-first operation
> Scope: scalability and stability of the Django backend (`config/` and the seven `*_Module` apps)
> Companion document: `docs/archive/REDESIGN_PLAN.md` (frontend, completed)
>
> **Revision 1.1 — Local-first scope decision.** The project runs locally and will not go online for now. Sections 3–9 describe the **future online target**; they are deliberately deferred. What was actually implemented now — using only SQLite and standard Django, with no Redis, Celery, PostgreSQL, object storage or external services — is documented in **§12**. The code keeps the future seams open (database-aware row locks, autosave v2 protocol, optional PostgreSQL switch).

> **Post-implementation update (2026-12-20).** The project now also supports PostgreSQL (`ARIO_DB_BACKEND=postgres`), was migrated to a local PostgreSQL 17 instance for benchmarking, and fixed the P0/P1/P2 findings of the benchmark — see `docs/archive/FIXES_REPORT.md` and `docs/archive/BENCHMARK_REPORT.md`. Redis/Celery/object storage remain intentionally deferred; `docs/DEPLOYMENT.md` covers the production topology for a single-host deployment.

---

## 0. Executive summary

**Verdict.** Ario is a well-organized modular monolith, and it should stay one. The code already has the right seams — `services.py`, `selectors.py`, `grading.py`, `access.py`, partial unique constraints, an idempotent submit, server-side deadline enforcement and 226 tests. Nothing here justifies a rewrite or a move to microservices.

**What is actually wrong.** The ceiling is not the application code; it is the runtime around it:

1. **SQLite has a single writer.** Every autosave, submit, integrity event, login attempt and attempt start serializes behind one file lock, and the code works around the missing row locks with `UPDATE … SET updated_at = updated_at` hacks.
2. **The autosave path is write-amplified.** The browser re-sends the *full* answer snapshot ~620 ms after each change, and the server rewrites *every* answer row one by one inside a global write lock.
3. **Side effects live inside request transactions.** Submitting grades every question, saves each answer individually and creates notifications while holding the write lock — exactly when hundreds of students submit at the deadline.
4. **There is no cache, no background worker, and no scheduler.** Badge counts hit the database on every authenticated request, the live-monitoring feed runs ~8 aggregate queries per teacher per poll, reminders depend on an external cron, and abandoned attempts never expire until the student returns.
5. **There is no defined production topology or observability.** No WSGI server, proxy, container image, health endpoint, metrics, tracing or backup/restore procedure is committed. Media is local disk and blocks horizontal scaling.

**Target.** A stateless Django web tier behind a reverse proxy, backed by **PostgreSQL 16** (primary + read replica, PITR backups), **Redis 7** (cache, rate limits, broker), **Celery workers + beat**, a **transactional outbox** for side effects, **private object storage** for uploads, and OpenTelemetry-based observability. Sessions deliberately stay in PostgreSQL so authentication never depends on Redis.

**Path.** Four phases, ~14 weeks with 2–3 backend engineers. Phase 1 alone (~3 weeks) removes the hard ceiling and the operational blind spots; every later phase is independently shippable and reversible. *(Revision 1.1: all four phases are deferred until the project goes online; §13 lists the local-only subset that shipped instead.)*

| Target | Value |
|---|---|
| Availability during exam windows | 99.9% monthly |
| Autosave latency (p95 / p99, server-side) | ≤ 150 ms / ≤ 400 ms |
| Submit latency (p95, including grading) | ≤ 600 ms |
| Outbox dispatch lag (p95) | < 5 s |
| RPO / RTO | ≤ 5 min / ≤ 60 min |

---

## 1. Design principles

1. **Keep the modular monolith; extract only at proven seams.** Microservices, Kafka, Kubernetes and CQRS would add operational load without addressing any current bottleneck.
2. **PostgreSQL is the single source of truth.** Cache, queue and search indexes are derived state and must be rebuildable.
3. **Short transactions, no I/O inside locks.** Never send email, call a provider or run a fan-out while holding a row lock.
4. **Async everything that is not needed for the response — through an outbox, not fire-and-forget.** Lost notifications are a correctness bug, not a performance trade-off.
5. **The web tier is stateless.** State lives in PostgreSQL, Redis or object storage; any instance can serve any request.
6. **Choose boring, managed components and optimize for a small team's operability.**
7. **Every SLO has a dashboard, an alert and a load test.** Measure before and after each phase.
8. **Expand → migrate → contract.** Schema and protocol changes ship in backward-compatible steps so deploys are rolling and reversible.

---

## 2. Current-state assessment (evidence-based)

### 2.1 What is already good — preserve it

- Clear app boundaries with service/selector layers (`Attempts_Module/services.py`, `Exams_Module/selectors.py`, `Questions_Module/grading.py`).
- Correct concurrency primitives for SQLite: unique constraints, partial unique index for one active attempt, retry on `attempt_no` collision, idempotent submit.
- Server-authoritative deadline and answer-key secrecy, covered by tests.
- Client-side resilience in `static/js/exam.js`: serialized in-flight saves, localStorage fallback, keepalive flush on teardown.
- Sensible production settings (`config/settings/prod.py`): secure cookies, HSTS, SSL redirect, hashed static files, secrets from env.
- 226 automated tests and an explicit `check` command — the safety net for this refactor.

### 2.2 Findings

| # | Finding | Evidence in the repository | Impact at scale |
|---|---|---|---|
| F1 | SQLite single-writer database | `config/settings/base.py:85-91`; lock emulation via `UPDATE … updated_at` in `Attempts_Module/services.py:98-101` and `:162-167` (`select_for_update()` is ignored by SQLite) | All writes serialize; concurrent exam starts and autosaves queue behind one lock and surface as "database is locked" after the 20 s timeout |
| F2 | Autosave sends a full snapshot and rewrites every answer row | `static/js/exam.js:578-629` (full `answers` + `flags`, 620 ms debounce); `Attempts_Module/services.py:180-218` (per-row `save()`, question reload, write lock per request) | A 20-question exam ≈ 22 row writes + 1 global lock per autosave per student; 500 active students typing = thousands of serialized writes per second |
| F3 | Submit holds the global write lock across grading and notifications | `Attempts_Module/services.py:221-314` (per-question loop, per-answer `save()`, two inline `notify()` calls) | Deadline stampede: hundreds of submits arrive within the same minute and serialize; latency grows linearly with cohort size |
| F4 | No cache layer | Zero `django.core.cache` usage; `Core_Module/context_processors.py:12-36` runs 2 aggregate queries on every authenticated request; `Exams_Module/views_teacher.py:1169-1237` runs ~8 queries per live-feed poll (`static/js/manage.js:110-113`, 10 s interval) | Database load grows with page views and with every open teacher dashboard, independent of useful work |
| F5 | No background execution or scheduler | Inline `notify()`; email defaults to console backend; `Notifications_Module/services.py:19-24` states reminders rely on external cron; expiry is lazy in `ensure_attempt_writable` (`services.py:152-159`) | Abandoned attempts stay `in_progress` forever, polluting live monitoring and dashboards; emails and exports block requests; reminders silently stop if cron is missing |
| F6 | No production topology | No Dockerfile, Gunicorn/Uvicorn config, proxy config, health endpoints or backup scripts in the repo; local `FileSystemStorage` media (`Attempts_Module/models.py:17-25`) | Cannot run more than one app instance (uploads live on one disk); no readiness signal for load balancers; no recovery procedure |
| F7 | Module coupling and oversized view modules | `Attempts_Module/views.py` = 1,226 lines; `Exams_Module/views_teacher.py` = 1,342 lines; `Exams_Module` views/selectors import `Attempts_Module` models; function-local import in `Attempts_Module/services.py:362` signals a cycle | Hard to test and change safely; blocks any future extraction of the exam-delivery domain |
| F8 | Login throttling writes to the primary database | `Accounts_Module/throttle.py:1-9` (DB-backed `LoginAttempt` table) | Adds write contention to the same locked database precisely under attack or login spikes |
| F9 | Single point of failure | App, database and media on one host; no replication, PITR or restore drill documented | One disk or host failure loses the platform; no stated RPO/RTO |
| F10 | Framework currency | `Django==4.2.28`; Django 4.2 LTS reached end of extended support in April 2026 | No further security patches; the upgrade to a supported LTS (5.2, supported to April 2028) should ride with Phase 1 while the 226-test suite is fresh. **Resolved 2026-12-16** (security audit SEC-01): upgraded to Django 5.2.20 LTS, 295 tests OK |

> **Context matters.** The current demo database is tiny (15 users, 15 exams, 17 attempts, 74 questions). SQLite is fine *today*. This design is for the next 12–18 months: a scheduled exam with several hundred to a few thousand concurrent students, and an operations model that survives a bad night.

### 2.3 Capacity model (assumptions to validate with load tests)

Assumed peak: **1,000 concurrent examinees** in a 20-question exam, 50 teachers watching live feeds.

| Workload | Naive estimate | Current design | Target design |
|---|---|---|---|
| Autosave | 250–500 req/s while students type (one save per active student every 2–4 s) | ~5,000–10,000 row writes/s, all serialized by one SQLite lock → fails far below this | 1 row lock + 1 multi-row upsert per request → trivial for PostgreSQL at 2–4 vCPU |
| Attempt start | 300–1,000 starts within 10 s (30–100/s) | Every start touches the same `Exam` row and takes the global lock | Advisory lock per `(exam, student)`; no exam-wide hot row |
| Submit burst | 1,000 submits in the final 60 s (~17/s, peak 50/s) | Grading + ~40 writes + notifications inside the global lock | Per-attempt row lock, batch writes, outbox; parallel across students |
| Live monitoring | 50 teachers polling every 10 s = 5 req/s × ~8 queries | 40 aggregate queries/s on the primary | Cached 2 s snapshot per exam; 1–3 queries per cache miss |
| Page views | Badge counts per authenticated request | 2 aggregate queries per request | 1 Redis `GET` (cached counters, invalidated on write) |

---

## 3. Target architecture

### 3.1 Logical view

```mermaid
flowchart TB
    C["Browser clients"] --> P["Edge / reverse proxy<br/>TLS · rate limits · static files"]
    P --> W["Django web tier<br/>stateless · N instances"]
    W --> DB[("PostgreSQL 16<br/>primary + read replica")]
    W --> R[("Redis 7<br/>cache · broker · rate limits")]
    W --> S[("Object storage<br/>private uploads")]
    DB -->|"outbox events"| A["Celery workers + beat"]
    R -->|"queued jobs"| A
    A --> DB
    A --> S
    O["Observability<br/>logs · metrics · traces · alerts"] -.-> W
    O -.-> A
```

### 3.2 Components

| Component | Responsibility | Sizing (starting point) |
|---|---|---|
| Reverse proxy (nginx / Caddy / cloud LB) | TLS termination, HTTP/2, gzip/brotli, static files from `staticfiles/`, `limit_req` at the edge, request IDs, `/healthz` and `/readyz` routing | 1 small instance or managed LB |
| Django web tier | All HTTP views: pages, autosave, submit, live feed; no local state; rolling deploys | 2 instances × 2 vCPU / 4 GB; 3–4 Gunicorn workers each (`gthread`, 2 threads) |
| PostgreSQL 16 | Source of truth; row-level locking, `SELECT … FOR UPDATE SKIP LOCKED`, JSONB, PITR | Managed HA instance, 2–4 vCPU / 8 GB, 1 async read replica |
| Redis 7 | Cache, login/autosave rate-limit counters, Celery broker, live-feed snapshots. **Not** the session store | Managed 1 GB, AOF `everysec` |
| Celery workers + beat | Side effects and scheduled work: notifications, email, reminders, expiry sweeper, outbox relay, exports | 1–2 worker hosts, autoscaled by queue depth |
| Object storage (S3-compatible) | Private answer uploads, exports; short-lived signed URLs | Bucket with lifecycle rules |
| Observability | JSON logs, Prometheus metrics, OpenTelemetry traces, error tracking (Sentry), alerting | Managed or self-hosted stack |

### 3.3 Why this shape

- **Stateless web tier + shared Postgres/Redis/object storage** is the minimum change that makes horizontal scaling possible. Today local media and SQLite make a second instance impossible.
- **PostgreSQL replaces SQLite** because it provides real row locks, partial indexes, JSONB, `SKIP LOCKED`, replication and point-in-time recovery — the primitives the write path already pretends to have.
- **Redis is an accelerator, never a dependency for correctness.** Sessions remain in PostgreSQL, so an authentication outage cannot be caused by Redis; the outbox holds events while the broker is down; cache misses fall back to the database.
- **Celery + outbox** keeps request transactions short and makes side effects retryable and observable without introducing a second source of truth.
- **No microservices.** The only plausible extraction seam is exam delivery (`Attempts_Module`), and it should be considered only after Phase 4 if independent scaling or team ownership demands it.

---

## 4. Key design decisions (ADR summary)

| ID | Decision | Choice | Rejected alternatives | Rationale |
|---|---|---|---|---|
| ADR-01 | Primary database | PostgreSQL 16 managed, primary + async replica, PITR; `psycopg` 3 | Tuned SQLite / WAL; MySQL | Row-level locks, `SKIP LOCKED`, partial unique indexes, replication, PITR; Django supports it natively |
| ADR-02 | App runtime | Gunicorn (sync or `gthread`) behind a reverse proxy; same image for web, worker and beat | `runserver`; ASGI everywhere | Sync WSGI is simpler and sufficient; ASGI/Uvicorn only if SSE is adopted later |
| ADR-03 | Sessions | Stay in PostgreSQL (`SESSION_ENGINE` default) | Redis sessions | Auth must not depend on Redis; session volume is low and indexed; DB sessions survive cache flushes |
| ADR-04 | Cache, limits, broker | Redis 7: cache-aside with versioned keys and explicit invalidation; atomic `INCR`+`EXPIRE` for login and autosave limits | DB-backed throttle (`LoginAttempt`); locmem | Sub-millisecond reads, TTL semantics, shared across workers |
| ADR-05 | Async execution | Celery 5 with Redis broker; queues `default`, `notifications`, `exports`; `acks_late`, `prefetch_multiplier=1`, idempotent tasks, exponential retry | Threads; cron-only commands; Django-Q | Mature, well-understood ops; queue separation prevents exports from delaying notifications |
| ADR-06 | Side-effect delivery | Transactional outbox table written in the same transaction; relay publishes to Celery with `FOR UPDATE SKIP LOCKED`; consumers idempotent via `ProcessedEvent(event_id, consumer)` | Fire-and-forget `delay()` after commit; DB polling by UI | No lost events when broker is down; request transaction stays short; at-least-once + idempotency = effectively once |
| ADR-07 | Autosave protocol | v2: delta payload, client sequence number, single-transaction batch upsert, server revision; full snapshot still accepted as fallback | Current full-snapshot per-row rewrite; client-only debounce tuning | Cuts writes per save from O(questions) to O(changed answers); makes retries idempotent |
| ADR-08 | Grading placement | Keep closed-question grading synchronous inside the submit transaction (pure CPU, small, needed for immediate results), rewritten as in-memory scoring + one batch write; all side effects via outbox | Grading in a worker (breaks immediate result UX); current per-row saves | Grading 20 questions is microseconds; the cost is I/O and lock hold time, which batching removes |
| ADR-09 | Attempt expiry | Explicit state machine; beat task expires overdue `in_progress` attempts every 30 s in batches; emits `attempt.expired` | Lazy expiry on student access only | Accurate live monitoring, teacher dashboards and attempt quotas without waiting for the student |
| ADR-10 | Live monitoring | Snapshot cached in Redis (2 s TTL) computed by 1–3 aggregate queries; ETag/304; keep 10 s polling; SSE optional later | Current ~8 queries per poll per teacher | 50 teachers → ≤1 query set per 2 s per exam instead of 40 queries/s |
| ADR-11 | Uploads | Private S3-compatible bucket; app validates type/size; download via existing ownership-checked view issuing a 60 s signed URL | Local `media/` on app host; public bucket | Multi-instance safe; uploads are never publicly addressable |
| ADR-12 | Observability | JSON logs with `request_id`/`user_id`; OpenTelemetry traces; Prometheus metrics; Sentry; `/healthz` (liveness) and `/readyz` (DB-critical readiness) | Console logging only | SLOs and alerts need data; readiness must not flap on non-critical Redis |
| ADR-13 | Deploy & migrations | Container image; rolling deploys; expand/contract migrations; `CREATE INDEX CONCURRENTLY`; feature flag for autosave v2 | Big-bang cutover; in-place schema edits | Zero-downtime, instantly reversible |
| ADR-14 | Framework | Upgrade Django 4.2 → 5.2 LTS during Phase 1; pin Python 3.12/3.13 for images until the chosen LTS and Celery officially support 3.14 | Staying on 4.2; jumping to a non-LTS | 4.2 is out of security support since April 2026; 5.2 is supported to April 2028. **Done 2026-12-16** (now on 5.2.20 LTS; Python 3.14 verified with the 295-test suite) |

---

## 5. Hot-path designs

### 5.1 Attempt start (stampede-safe)

Current code locks the exam row (`UPDATE Exam SET updated_at = …`) so two concurrent starts cannot both pass the checks. That serializes every start for the same exam on one hot row.

Target flow:

1. Read exam snapshot from Redis (question IDs, shuffle policy, limits; versioned key, invalidated on exam edit/publish); fall back to DB on miss.
2. `SELECT pg_advisory_xact_lock(hashtextextended(exam_id || ':' || student_id, 0))` — serializes only the same student's concurrent starts, never the whole exam.
3. Return the active attempt if it exists and is not expired; otherwise create `attempt_no = max + 1` and insert. The existing partial unique constraint `unique_active_attempt_per_student_exam` remains the safety net; keep the retry loop.
4. Emit `attempt.started` to the outbox (teacher notification is handled asynchronously).
5. Invalidate the live-feed snapshot for the exam.

### 5.2 Autosave v2

| Aspect | Current | Target |
|---|---|---|
| Payload | Full snapshot of all answers + flags every ~620 ms after a change | Only answers/flags changed since the last acknowledged save; full snapshot allowed for recovery |
| Ordering | None | `client_seq` (millisecond timestamp, monotonic per tab); server stores `last_client_seq` and ignores replays/stale requests |
| Database work | Write lock + reload questions + per-row `save()` for every answer | `SELECT … FOR UPDATE` on the attempt row, validate only referenced question IDs, one `bulk_create(update_conflicts=True, unique_fields=["attempt", "question"], update_fields=[...])`, bump `revision` |
| Idempotency | Implicit last-write-wins | Replay-safe: `client_seq ≤ last_client_seq` returns the current revision without writing |
| Multi-tab | Last write wins per row | Same per-answer last-write-wins semantics; a stale tab can no longer overwrite answers it did not touch |
| Failure behavior | Client retries and localStorage fallback | Unchanged (already good); server returns `400` at deadline, `409` for stale sequence with the authoritative revision |

Server logic (single transaction):

```python
with transaction.atomic():
    attempt = Attempt.objects.select_for_update().get(pk=pk, student=request.user)
    ensure_writable(attempt)                      # status + deadline, strict
    if client_seq <= attempt.last_client_seq:     # replay or stale tab
        return current_revision(attempt)
    # validate only keys present in payload against attempt.question_order
    # bulk upsert answers (explicit updated_at), set last_client_seq, revision += 1
# commit; no side effects inside the transaction
```

`bulk_create` bypasses `auto_now`, so set `updated_at` explicitly and include it in `update_fields`. Django 4.2 supports `update_conflicts` on PostgreSQL.

### 5.3 Submit and grading

State machine: `in_progress → submitted` (needs manual review) `→ graded`; `in_progress → graded` when every question is auto-gradable; `in_progress → expired` only via deadline. `expired` is terminal.

Submit transaction:

1. `SELECT … FOR UPDATE` on the attempt row.
2. If already `submitted`/`graded`, return the existing result (idempotent, as today).
3. Validate `require_all` against prefetched answers; grade in memory with the existing `grade_question()` — no database calls inside the loop.
4. Persist all changed answers in one `bulk_update` and the attempt in one `save()`; apply negative marking and floor-at-zero exactly as today (this logic is correct and must not change).
5. Insert outbox events in the same transaction: `attempt.submitted` and `notification.requested` entries for student and teacher.
6. Commit. Target: one row lock, ~4 statements, < 100 ms of database work even with 20 questions.

Workers then handle notifications, email, achievements, analytics and certificate revocation on regrade — each idempotent, retried with backoff, and observable through queue depth and outbox lag.

Manual grading keeps its transaction (single answer + aggregate `Sum` + status recompute) and emits `attempt.regraded`; the certificate deletion on a failing regrade can stay in the same transaction because it is one indexed delete.

### 5.4 Expiry, reminders, schedules

| Beat task | Frequency | Behavior |
|---|---|---|
| `relay_outbox` | every 1 s | Claim up to 100 unpublished events with `FOR UPDATE SKIP LOCKED`, publish to Celery, mark `published_at`; archive after 7 days |
| `expire_overdue_attempts` | every 30 s | Batch-expire `in_progress` attempts with `deadline_at < now - 5 s`; emit `attempt.expired`; invalidate live snapshots |
| `send_deadline_reminders` | hourly | Existing `send_deadline_reminders()` logic moved to a Celery beat task; idempotent per student/exam/window |
| `prune_stale_state` | daily | Delete expired login-throttle keys, old outbox rows, orphaned uploads per retention policy |

### 5.5 Live monitoring

`ExamLiveView` computes a snapshot per exam (counts by status, distinct participants, active list with answered counts, recent submissions, integrity totals) in 1–3 queries, stores it in Redis for 2 s, and returns `ETag`/`304` when unchanged. The teacher page keeps its 10 s polling (already pauses when the tab is hidden). SSE is a later option if sub-2-second freshness is required; it is not needed for the current UX.

### 5.6 Notifications and email

- Request path never sends email. It writes an outbox event.
- A `notifications` consumer creates `Notification` rows in `bulk_create` (class broadcasts become one insert, not N) and enqueues email delivery separately.
- Email goes through a real provider (SMTP or API) with retries and a dead-letter path; the console backend remains dev-only.
- Every consumer first inserts `(event_id, consumer)` into `ProcessedEvent` with `ON CONFLICT DO NOTHING`; if the row already existed, the event is skipped. This makes at-least-once delivery safe.

---

## 6. Data layer

### 6.1 PostgreSQL cutover

1. Add `psycopg[binary]` 3 and `dj-database-url`; read `DATABASE_URL`; set `CONN_MAX_AGE=30`, `CONN_HEALTH_CHECKS=True`, `connect_timeout=5`, `application_name=ario-web` / `ario-worker`.
2. Provision PostgreSQL 16 (same region as the app), create roles: `ario_app` (DML only), `ario_migrate` (DDL), `ario_readonly` (reporting/replica).
3. Run `migrate` on an empty database; load data (`dumpdata`/`loaddata` or `pgloader`; the dataset is small). Verify row counts and spot-check checksums.
4. Run the full 226-test suite against PostgreSQL in CI (`DATABASES` override) before the cutover; keep SQLite for local dev and fast tests.
5. Remove the SQLite lock hacks: replace the `UPDATE … updated_at` touches with `select_for_update()`; keep every constraint — partial unique indexes work natively in PostgreSQL.
6. Cut over in a short maintenance window (single-node SQLite means downtime is minutes, not hours); keep the SQLite file as an instant rollback snapshot.

Schema notes:

- `Answer(attempt, question)` unique constraint and `Attempt(exam, student, status)` / `(exam, needs_review)` / `(deadline_at)` indexes are already appropriate. Add a composite `(exam, status)` index if the live feed's plan shows a sequential scan at volume.
- `Notification(recipient, is_read)` index already exists and serves the badge count.
- New columns on `Attempt`: `revision` (positive integer), `last_client_seq` (bigint), plus `OutboxEvent`, `ProcessedEvent`, and `GradeAudit` tables.
- JSONFields map to `jsonb`; no GIN indexes until payloads are actually queried.
- UUIDv4 primary keys on `Attempt` are fine at this scale; revisit (UUIDv7 or bigint internal key) only if attempts reach tens of millions.

### 6.2 Connections and replica

- Up to 4 app instances: rely on persistent connections (`CONN_MAX_AGE=30`, health checks) and keep total connections under ~80.
- Beyond that, add PgBouncer in transaction pooling mode; disable psycopg3 prepared statements (`prepare_threshold=None`) to avoid pooler surprises.
- The read replica serves heavy read-only work only (CSV exports, analytics, sitemap/report generation) via an explicit `.using("replica")`. Never route auth, autosave, submit or live monitoring to the replica — replication lag would break correctness.

### 6.3 Backup, DR and lifecycle

- Managed automated backups + PITR (7–30 days retention); nightly logical dump to object storage; monthly automated restore verification.
- Targets: **RPO ≤ 5 min, RTO ≤ 60 min**; a written runbook and a quarterly restore drill (Phase 4 game day).
- Redis is cache and broker: AOF `everysec` keeps queued jobs; correctness never depends on Redis because the outbox retains undispatched events.
- Retention: archive attempts/answers older than N months to cold storage; prune read notifications and outbox rows; enable `pg_stat_statements`; monitor bloat and slow queries.

---

## 7. Reliability engineering

### 7.1 SLOs

| SLI | Target | Measurement |
|---|---|---|
| Availability (exam window, monthly) | 99.9% | Proxy 5xx rate + synthetic checks |
| Autosave latency p95 / p99 | ≤ 150 ms / ≤ 400 ms | Server middleware histogram (excluding client network) |
| Submit latency p95 | ≤ 600 ms | Server middleware histogram |
| Authenticated page TTFB p95 | ≤ 300 ms | Server middleware histogram |
| Live feed p95 | ≤ 250 ms | Endpoint histogram |
| 5xx rate | < 0.1% of requests | Proxy + app metrics |
| Outbox lag p95 | < 5 s | `now() - occurred_at` of unpublished events |
| Notification delivery p95 | < 60 s | Row creation timestamp vs event timestamp |
| RPO / RTO | ≤ 5 min / ≤ 60 min | Restore drill report |

### 7.2 Failure modes and mitigations

| Failure | Blast radius | Mitigation | Residual risk |
|---|---|---|---|
| Primary DB failover | 15–60 s of write errors | Managed HA; retries with backoff on idempotent endpoints; client already retries autosave and keeps localStorage copy | In-flight saves retried; no answer loss |
| Redis outage | Cache misses; rate limiting fails open; queue pauses | DB fallback for reads; outbox holds events; sessions in PostgreSQL so login/session unaffected; AOF on | Higher latency, delayed notifications; alert on Redis health |
| Worker crash or backlog | Delayed notifications/exports | `acks_late`, idempotent consumers, separate queues, queue-depth autoscaling, alerts | Side effects delayed, never lost |
| Relay crash | Outbox grows | Stateless relay task restarted by beat/worker; `SKIP LOCKED` allows concurrent relays; lag alert | Delayed side effects |
| Deadline submit burst | Latency spike | Per-attempt locks, batch writes, outbox, pre-scale schedule, load-tested 2× peak | None if capacity test passes |
| Bad deploy | Errors on new version | Rolling deploy, readiness gate, backward-compatible migrations, feature flag, one-command rollback | Brief elevated errors during rollback |
| Upload abuse | Disk/egress cost | Object storage, existing type/size validation, edge and per-user rate limits, lifecycle rules | Cost only |
| Accidental data deletion | Data loss | PITR, separate DB roles, no ad-hoc prod writes, guarded deletes (already in place) | Recovery within RPO |

### 7.3 Graceful degradation

- If Redis is unavailable, the app serves from PostgreSQL with higher latency; autosave and submit still succeed.
- If workers are down, students still get results (grading is synchronous); notifications and emails drain when workers return.
- During a database failover, the client-side retry + localStorage buffer in `exam.js` already prevents answer loss — keep this behavior and add a visible "saving…/retrying" state.
- `/readyz` checks only critical dependencies (database). Redis health is a metric/alert, not a readiness gate, so a cache outage never drains the load balancer.

### 7.4 Security hardening (delta)

- Separate database roles (app DML, migration DDL, read-only reporting); secrets from a secret manager; `SECRET_KEY_FALLBACKS` for rotation.
- Private object storage with 60-second signed URLs; keep `AnswerFileView` as the authorization gate.
- Move login throttling to Redis (atomic `INCR` + `EXPIRE`, same 5-failures/10-minutes policy); add per-user autosave limits (e.g., 5 req/s burst 10) at the proxy and app.
- Restrict `/admin/` at the proxy (IP allowlist or SSO) and require 2FA for staff.
- CSP header (audit inline scripts first), `manage.py check --deploy` in CI against production settings, `pip-audit` and dependency updates.
- Append-only `GradeAudit` row for every manual grade/regrade (actor, old → new points, timestamp, reason).

---

## 8. Observability

| Signal | Implementation | Key views / alerts |
|---|---|---|
| Logs | JSON lines with `request_id`, `user_id`, route, status, latency; no PII or secrets | Error log stream; 5xx grouped by route |
| Metrics | Prometheus via `django-prometheus` + Celery/Redis exporters | RED per route; USE per host; business: concurrent examinees, autosaves/s, submit rate, queue depth, outbox lag, DB connections and lock waits, cache hit ratio |
| Traces | OpenTelemetry for Django, psycopg, Redis, Celery; 10% sampling, 100% on errors | Slow submit/autosave traces |
| Errors | Sentry with release tagging | New-issue and regression alerts |
| Health | `/healthz` (process), `/readyz` (DB `SELECT 1`) | Load balancer + uptime checks |
| Dashboards | Service overview; **exam-day dashboard** (live examinees, autosave p95/errors, submit throughput, live-feed latency, DB write latency) | Paged alerts: 5xx > 1% for 5 min; autosave p95 > 300 ms for 10 min; outbox lag > 30 s; queue depth > 1,000; backup failed; disk > 80%; DB CPU > 80% for 10 min |

---

## 9. Delivery roadmap

| Phase | Window | Workstreams | Exit criteria | Rollback |
|---|---|---|---|---|
| **1 · Stabilize** | Weeks 1–3 | PostgreSQL 16 + cutover; remove lock hacks; Gunicorn + reverse proxy + container image; `/healthz` `/readyz`; secrets/env hygiene; PITR backups; structured logs + Sentry; Django 5.2 LTS upgrade; k6 harness | All tests green on PostgreSQL; 500-VU autosave load test p95 < 200 ms with 0 errors; restore drill passed; zero SQLite lock workarounds left | Keep SQLite snapshot; revert image tag |
| **2 · Decouple** | Weeks 4–7 | Redis; autosave v2 (delta + batch + `client_seq`); outbox + relay; Celery workers + beat; submit rewrite; expiry sweeper; reminders as beat task; Redis login throttle; live-feed snapshot cache; async notifications/email | Submit p95 < 600 ms at simulated 1,000-student deadline burst; outbox lag < 5 s; no side effects inside request transactions; no stale `in_progress` attempts older than 60 s | Feature flag `AUTOSAVE_V2`; old submit path behind a switch for one release |
| **3 · Scale** | Weeks 8–11 | Private object storage for uploads; read replica for exports/reports; connection pooling; cache catalog/dashboard selectors with explicit invalidation; app-tier autoscaling; 2× peak load test | 2,000-VU mixed scenario passes SLOs; no media on app hosts; cache hit ratio > 80% on catalog | Bucket sync back to local storage; disable cache via setting |
| **4 · Harden** | Weeks 12–14 | DR game day; SLO alerts wired to on-call; chaos drills (kill Redis, pause workers, fail over DB); modular cleanup (split oversized view modules, break `Attempts ↔ Exams` cycles, add domain-boundary tests); runbooks | Game day meets RTO ≤ 60 min; every alert has a runbook link; no cross-module model imports in views | N/A (process and code hygiene) |

Indicative effort assumes 2–3 backend engineers plus part-time DevOps; phases can overlap. **Phase 1 is the non-negotiable minimum** — it removes the hard scaling ceiling and the operational blind spots.

---

## 10. Testing strategy

- **CI matrix:** SQLite for fast local runs and PostgreSQL 16 as a service container for every pull request; PostgreSQL becomes authoritative at the end of Phase 1.
- **Concurrency tests** (`TransactionTestCase` + threads against PostgreSQL): 20 parallel `start_attempt` for one student → exactly one active attempt; parallel autosaves to different answers → no lost rows; parallel submits → graded once, outbox events written once; duplicate consumer delivery → one notification.
- **Load tests** committed under `loadtest/` and run nightly: start stampede (500 VUs / 30 s), steady autosave (1,000 VUs, 1 req/3 s), deadline burst (1,000 submits / 60 s), live polling (100 teachers). Thresholds are release gates.
- **Fault injection:** kill Redis mid-run, pause workers, stop the relay; verify autosave/submit keep working and the outbox drains afterwards.
- **Migration rehearsal:** restore a production-like dump into PostgreSQL, time migrations, run smoke tests; practice PITR restore to a scratch instance.
- **Protocol tests:** autosave v1 and v2 clients both pass during the transition; `client_seq` replay and stale-tab cases covered.

---

## 11. Assumptions, risks, open questions

**Assumptions.** Peak 1,000–5,000 concurrent examinees within 12 months; single region; 2–4 backend engineers; managed PostgreSQL/Redis/object storage (or equivalent self-hosted capacity) is acceptable; no payment flows.

**Risks.** (a) *Operational learning curve* for Celery/Redis — mitigate with three queues, runbooks and Phase 2 exit criteria; (b) *over-engineering* — mitigate with phase gates and explicit exit criteria; (c) *runtime compatibility* — Django 5.2 LTS and Celery must officially support the chosen Python version, so pin Python 3.12/3.13 for images until verified; (d) *provider constraints* — if managed services are unavailable, self-hosted PostgreSQL/Redis/MinIO add ops load and should be budgeted explicitly.

**Open questions for the product owner.**

1. Expected peak concurrency and the exam calendar (are there fixed-time national exams with thousands of simultaneous starts?).
2. Hosting constraints: which cloud/colocation providers are acceptable, and is managed PostgreSQL/Redis/object storage available?
3. Team size and on-call capacity — decides managed vs self-hosted for PostgreSQL, Redis and observability.
4. At deadline, should abandoned attempts expire as today, or auto-submit the saved answers? What grace period is acceptable for in-flight autosaves?
5. Real email/SMS provider for notifications and password resets.
6. Data retention for attempts, uploads, notifications and logs.
7. Is 10-second freshness enough for teacher live monitoring, or is sub-2-second (SSE) required?

---

## 12. Local-first implementation (Revision 1.1 — 2026-12-16)

**Decision.** The project stays local and offline for now. The online target (PostgreSQL, Redis, Celery/outbox, object storage, proxy/containers, OpenTelemetry, Django 5.2 LTS upgrade) is deferred in full; adding those services locally would add operational burden without a user-facing benefit. Instead, the parts of the design that remove real local pain — write amplification, long write transactions, abandoned attempts, missing health checks, `.env` not being read — were implemented against SQLite with zero new dependencies.

### 12.1 Implemented in code

| Change | Files | Effect |
|---|---|---|
| **Autosave v2 (delta + batch + idempotency)** | `Attempts_Module/services.py` (`save_answers`, `SaveResult`), `Attempts_Module/views.py` (`AutosaveView`), `Attempts_Module/models.py` (`revision`, `last_client_seq`), migration `0005`, `static/js/exam.js` | The browser sends only changed answers/flags with a `client_seq` timestamp; the server upserts only those keys in one insert + one update instead of rewriting every answer row. Replays and older requests are acknowledged without writing. Full snapshots (final submit flush, pagehide keepalive, legacy clients) remain supported. Response now includes `revision` and `stale`. |
| **Batch grading on submit** | `Attempts_Module/services.py` (`_submit_attempt`) | Grades in memory and persists all answers with `bulk_create` + `bulk_update`; one attempt update. Same scoring, penalty, review and notification semantics as before. |
| **Database-aware row locking** | `Attempts_Module/services.py` (`_row_locks_supported`, `_lock_attempt`, `start_attempt`, `attempt_transaction`) | Uses `select_for_update()` on PostgreSQL (per-attempt row; per-student row on start) and keeps the SQLite write-lock fallback. Switching backends needs no code change. |
| **Overdue-attempt sweep with rescue grace** | `Attempts_Module/services.py` (`expire_overdue_attempts`), `Attempts_Module/management/commands/expire_attempts.py` | Expires `in_progress` attempts overdue beyond a grace window (default 24 h) in one statement. Deliberately **not** run from teacher pages or live polling: the teacher's "rescue" deadline extension must keep working for a student whose connection dropped at the deadline. |
| **Live feed query reduction** | `Exams_Module/views_teacher.py` (`ExamLiveView`) | `submitted` and `pending_review` counts come from one aggregate instead of two queries; JSON contract unchanged. |
| **Health endpoints** | `Core_Module/views.py`, `Core_Module/urls.py` | `GET /healthz/` (process alive) and `GET /readyz/` (database `SELECT 1`; `503` when down), `no-store`. |
| **`.env` auto-loading** | `config/settings/base.py` (`_load_dotenv`) | A dependency-free parser loads `BASE_DIR/.env`; shell environment variables still win. Previously `.env.example` was documented but never read. |
| **Optional PostgreSQL switch** | `config/settings/base.py`, `.env.example` | `ARIO_DB_BACKEND=postgres` + `ARIO_DB_*` selects PostgreSQL (`CONN_MAX_AGE=30`, `CONN_HEALTH_CHECKS=True`); default remains SQLite. Requires `pip install "psycopg[binary]"` only when used. |
| **Tests & docs** | `Attempts_Module/tests_hardening.py`, `README.md`, `docs/PRODUCT.md` | 17 new tests (243 total): delta saves, replay/stale `client_seq`, flag-only deltas, legacy snapshots, batch submit, grace-window sweep, command output, health endpoints. A Playwright smoke test (`qa/smoke_autosave.py`) confirmed the browser sends a one-key delta, then a flag-only delta, with zero console errors. |

### 12.2 Verification at revision 1.1

- `python manage.py check` — 0 issues.
- `python manage.py test` — 243 tests OK (SQLite).
- `python manage.py makemigrations --check --dry-run` — no pending migrations.
- Migration `0005` applied to the local database after a backup (`backups/db_before_local_hardening_20261216.sqlite3`).
- `collectstatic` refreshed (`staticfiles/js/exam.js` matches `static/js/exam.js`).
- Browser smoke (isolated `qa/qa.sqlite3`): first autosave payload contained only the changed question out of 4 cards; second contained flags only; server returned `revision` 1 → 2 and the database matched.

### 12.3 Deferred until the project goes online — and what triggers each

| Deferred item | Revisit trigger |
|---|---|
| PostgreSQL 16 + replica + PITR | Going online, or more than a handful of concurrent writers; setting `ARIO_DB_BACKEND=postgres` is already supported |
| Redis cache / rate limits / sessions review | Authenticated traffic where per-request badge queries or login throttling writes matter |
| Celery + transactional outbox | Real email delivery, exports or notification fan-out that must not block requests; the outbox schema is in Appendix D |
| Object storage for uploads | More than one app instance, or public deployment where local `media/` is a liability |
| Reverse proxy, Gunicorn, containers, health-based routing | First public deployment (`/healthz/` and `/readyz/` already exist for it) |
| OpenTelemetry, Sentry, SLO alerting | First public deployment |
| ~~Django 5.2 LTS upgrade~~ | **Done 2026-12-16** (security audit SEC-01): upgraded to Django 5.2.20 LTS and Pillow 13.0.0; 295 tests OK on Python 3.14 |

### 12.4 Notes for the local operator

- Nothing new to install or run: no Redis, no worker, no proxy. `python manage.py runserver` remains the whole stack.
- Run `python manage.py expire_attempts` occasionally (or via Windows Task Scheduler) to clear long-abandoned attempts; default grace is 24 hours so the teacher's deadline-extension rescue is never broken.
- Run `python manage.py collectstatic` after editing `static/` so `staticfiles/` stays in sync.
- `GET /readyz/` is a quick way to confirm the local database answers before a demo.

---

## 13. Appendices

### A. New configuration surface

| Variable | Purpose |
|---|---|
| `DATABASE_URL` | PostgreSQL connection string (primary); `DATABASE_REPLICA_URL` optional |
| `REDIS_URL` | Cache, rate limits and Celery broker |
| `CELERY_TASK_ALWAYS_EAGER` | `1` only in local dev/tests |
| `OBJECT_STORAGE_ENDPOINT`, `OBJECT_STORAGE_BUCKET`, `OBJECT_STORAGE_ACCESS_KEY`, `OBJECT_STORAGE_SECRET_KEY` | Private uploads |
| `SENTRY_DSN`, `OTEL_EXPORTER_OTLP_ENDPOINT`, `OTEL_SERVICE_NAME` | Error tracking and tracing |
| `AUTOSAVE_V2` | Feature flag during the protocol rollout |
| `SECRET_KEY_FALLBACKS` | Zero-downtime key rotation |

### B. Autosave v2 contract

```json
POST /attempts/<uuid>/autosave/
{
  "client_seq": 1765872000123,
  "answers": {"17": {"choice": "b"}},
  "flags": {"17": true}
}
```

| Response | Meaning |
|---|---|
| `200 {"ok": true, "saved": 1, "revision": 128, "saved_at": "…"}` | Applied (or replay of an already-applied `client_seq`) |
| `400 {"ok": false, "error": "زمان آزمون به پایان رسیده است."}` | Attempt closed or deadline passed — client triggers time-up flow |
| `409 {"ok": false, "error": "…", "revision": 128}` | Stale `client_seq` from an older tab; client should refresh or send only its own dirty answers |
| `403` / `404` | Not the owner / not found (unchanged) |

Semantics: keys absent from `answers`/`flags` are untouched; `answers` may contain any subset of question IDs; sending the full set remains valid and is used for recovery after errors.

### C. Outbox event catalog

| Event | Producer | Consumers |
|---|---|---|
| `attempt.started` | `start_attempt` | Notifications (teacher), live-feed invalidation |
| `attempt.submitted` | `submit_attempt` | Notifications (student, teacher), email, achievements, analytics |
| `attempt.expired` | Expiry sweeper | Live-feed invalidation |
| `attempt.regraded` | Manual grading | Notifications (student), certificate revocation, audit |
| `notification.requested` | Any domain service | Notification writer (bulk insert), email delivery |
| `class.message` | Class broadcast | Notification fan-out |
| `exam.published` / `exam.updated` | Teacher exam actions | Cache invalidation (catalog, exam snapshot, sitemap) |

### D. Outbox schema sketch

```text
OutboxEvent
  id            bigint primary key
  event_id      uuid unique
  event_type    varchar(64)
  aggregate     varchar(64)      -- "attempt", "exam", "class"
  aggregate_id  varchar(64)
  payload       jsonb
  occurred_at   timestamptz
  available_at  timestamptz      -- retry backoff
  published_at  timestamptz null
  attempts      int default 0
  last_error    text
  index (published_at, available_at)

ProcessedEvent
  event_id   uuid
  consumer   varchar(64)
  unique (event_id, consumer)
```

### E. Definition of done for the refactor

- Production runs on PostgreSQL with no SQLite-specific lock code paths; all 226+ tests pass on PostgreSQL in CI.
- No request transaction performs network I/O or unbounded fan-out; all side effects flow through the outbox.
- Autosave p95 ≤ 150 ms and submit p95 ≤ 600 ms under the 1,000-student load profile.
- Every SLO in §7.1 has a dashboard and an alert; a restore drill has met RTO ≤ 60 min.
- The web tier can be scaled from 2 to 6 instances with no code or configuration change other than replica count.
