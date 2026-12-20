# Benchmark & load-test harness

Everything here is **isolated** from the real application data and from the AI
provider:

* `bench.sqlite3` is a throw-away copy of `db.sqlite3` with 2000 benchmark
  students, 2000 sessions, one 10-question exam with 2000 in-progress attempts
  and 2000 graded attempts (40,000 answers) on the existing 20-question exam.
  The real `db.sqlite3` / `media/` are never written to.
* `bench_settings.py` hard-disables AI (`AI_ENABLED=False`, empty key, base URL
  on a closed local port) and no script calls `/teacher/ai/*` or AI grading.
* Servers and the load generator run on `127.0.0.1` only.

The full reports (Persian) are at [`../docs/BENCHMARK_REPORT.md`](../docs/BENCHMARK_REPORT.md) and
[`../docs/FIXES_REPORT.md`](../docs/FIXES_REPORT.md); their charts and screenshots live in
[`../docs/images/benchmark/`](../docs/images/benchmark/).

## Layout

```
benchmark/
  bench_settings.py        isolated settings (BENCH_PROFILE=prodlike|dev)
  prod_check_settings.py   real config.settings.prod against the bench DB/static root
  scripts/
    prepare_bench_db.py    copies db.sqlite3 -> bench.sqlite3 and seeds bench data
    serve_waitress.py      prod-like WSGI server (Waitress, threads)
    start_stack.py         N Waitress workers + L4 round-robin proxy + WAL (S3)
    tcp_proxy.py           tiny asyncio TCP proxy used by start_stack
    browser_audit.py       Playwright audit: UI/UX, responsive, speed, axe-core
    lighthouse_run.py      Lighthouse runs for 10 key pages
    query_profile.py       Django test-client profiling: ms, SQL count, slow queries
    loadtest.py            async multi-process load generator + psutil monitor
    analyze.py             aggregates raw data -> analysis.json + charts
    verify_prod_static.py  collectstatic + render key pages under ManifestStaticFilesStorage
  data/                    generated at runtime, git-ignored
    seed_manifest.json     sessions, exam slugs, attempt ids (SQLite)
    seed_manifest_pg.json  same manifest for the PostgreSQL ario_bench database
    raw/                   JSON/CSV results (browser_audit, lighthouse_*, load_*, monitor_*)
    charts/                PNG charts (copies used in the report live in docs/images/benchmark/)
    screenshots/           Playwright screenshots
    logs/                  server/worker/proxy logs
  tools/                   axe.min.js + package.json (tracked); Lighthouse via `npm install` here
  _vendor/                 waitress + aiohttp (pip --target, not global; git-ignored)
```

Before running the harness, install its local-only dependencies:

```bash
pip install --target benchmark/_vendor waitress aiohttp psutil
(cd benchmark/tools && npm install lighthouse axe-core)   # Node.js required for Lighthouse
```

The benchmark database, raw results, logs and screenshots are **not** committed; they are
rebuilt by the scripts below. Report images are kept under `docs/images/benchmark/`.

## Quick start

Use the project's Python interpreter (Python 3.10–3.14; the original runs used Python 3.14).

```bash
PY="python"

# 1. isolated database + manifest
"$PY" benchmark/scripts/prepare_bench_db.py

# 2. prod-like server for browser/speed audits (port 8030)
BENCH_PROFILE=prodlike DJANGO_SETTINGS_MODULE=benchmark.bench_settings \
  "$PY" benchmark/scripts/serve_waitress.py --port 8030 --threads 16

# 3. browser audit + Lighthouse
"$PY" benchmark/scripts/browser_audit.py http://127.0.0.1:8030
"$PY" benchmark/scripts/lighthouse_run.py http://127.0.0.1:8030

# 4. backend profile (no server needed)
"$PY" benchmark/scripts/query_profile.py

# 5. load tests
#    S1: dev server (runserver, DEBUG=1) on 8020
#    S2: single Waitress on 8021 (serve_waitress.py --port 8021 --threads 16)
#    S3: 6x Waitress x 8 threads + proxy on 8022 + WAL (start_stack.py)
"$PY" benchmark/scripts/start_stack.py --workers 6 --threads 8 --proxy-port 8022 --tx-mode "" &
"$PY" benchmark/scripts/loadtest.py --profile mix --base-url http://127.0.0.1:8022 --port 8022 \
      --server-pid <supervisor_pid> --run-id s3_ramp --ramp 50,200,500,1000,1500,2000 \
      --stage-duration 25 --workers 4
"$PY" benchmark/scripts/loadtest.py --profile exam --base-url http://127.0.0.1:8022 --port 8022 \
      --server-pid <supervisor_pid> --run-id s3_exam_peak --vus 2000 --duration 90 \
      --autosave-interval 12 --start-spread 5 --workers 4

# 6. aggregate + charts
"$PY" benchmark/scripts/analyze.py

# 7. production static check (P0-1 regression guard, uses ManifestStaticFilesStorage)
"$PY" benchmark/scripts/verify_prod_static.py
```

### Running the load tests on PostgreSQL

The harness can use the local PostgreSQL server (database `ario_bench`) instead of the
SQLite copy. The password is taken from `BENCH_DB_PASSWORD` or, when unset, from
`ARIO_DB_PASSWORD` in the project `.env`; `CONN_MAX_AGE` defaults to 30 (set it to 0 to
see why a new connection per request collapses at 2000 VUs).

```bash
export BENCH_DB_BACKEND=postgres BENCH_DB_NAME=ario_bench
"$PY" benchmark/scripts/prepare_bench_db.py            # writes seed_manifest_pg.json
"$PY" benchmark/scripts/start_stack.py --workers 6 --threads 8 --proxy-port 8022 &
export BENCH_MANIFEST="benchmark/data/seed_manifest_pg.json"
"$PY" benchmark/scripts/loadtest.py --profile mix  --base-url http://127.0.0.1:8022 --port 8022 \
      --server-pid <supervisor_pid> --run-id pg2_steady_2000 --vus 2000 --duration 90 --workers 4
"$PY" benchmark/scripts/loadtest.py --profile exam --base-url http://127.0.0.1:8022 --port 8022 \
      --server-pid <supervisor_pid> --run-id pg_exam_peak --vus 2000 --duration 90 \
      --autosave-interval 12 --start-spread 5 --workers 4
```

## Load-test profiles (`loadtest.py`)

| profile | what it does |
|---|---|
| `mix` | realistic mix: 55% anonymous browsing, 25% student panel, 12% exam runner + autosave every 12 s, 8% teacher pages |
| `exam` | all VUs open the exam runner once, then POST delta autosave every `--autosave-interval` seconds |
| `login` | one-shot burst: GET /login/ → POST credentials → GET /dashboard/ (PBKDF2 1,000,000 iterations) |
| `submit` | one-shot burst: POST /attempts/<id>/submit/ for `--vus` students starting at `--submit-base` |
| `manage` | teachers repeatedly open the 2000-participant exam manage page |
| `anon` | anonymous browsing only |

`--start-spread N` staggers VU start times over N seconds (used for 2000-VU
runs to avoid a local proxy accept-queue artifact at t=0). `--server-pid`
should be the supervisor/process whose whole tree is sampled by the monitor.

## Notes

* Finding P0-1 (`{% static '' %}` failing under `ManifestStaticFilesStorage`) is
  fixed: `templates/base.html` now uses `{% get_static_prefix %}` and
  `bench_settings.py` (prodlike) uses `CompressedManifestStaticFilesStorage`
  like the real `config.settings.prod`. `verify_prod_static.py` checks the real
  production settings end to end.
* `browser_audit.py` renders sections deferred with `content-visibility:auto`
  (`.home-defer`) before measuring styles — Chromium returns UA-default computed
  styles for skipped subtrees, which otherwise shows up as fake contrast/tap-target
  failures.
* Results before and after the fixes are in `../docs/BENCHMARK_REPORT.md` and
  `../docs/FIXES_REPORT.md`; raw data is regenerated by re-running the harness.
* `BENCH_SQLITE_TUNED=1` (set by `start_stack.py`) applies `PRAGMA
  synchronous=NORMAL` + `busy_timeout=20000` per connection via the
  `connection_created` signal; `BENCH_TX_MODE=IMMEDIATE` sets Django's SQLite
  `transaction_mode` option. Neither changes project code.
* Vendored packages (`_vendor/`: waitress, aiohttp, psutil) and Lighthouse/axe
  (`tools/node_modules/`) are local to this folder, git-ignored, and are not added to `requirements.txt`.
