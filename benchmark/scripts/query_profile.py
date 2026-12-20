"""Server-side profile of every key page/endpoint using Django's test client.

For each case it records: status, response time (median of 3 warm runs), HTML
size (raw + gzip), SQL query count, total SQL time and the most expensive /
most repeated queries (N+1 detection).

Usage:
    python benchmark/scripts/query_profile.py
Writes benchmark/data/raw/query_profile.json
"""

import gzip
import json
import os
import re
import statistics
import sys
import time
from collections import defaultdict
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parents[2]
BENCH_DIR = PROJECT_DIR / "benchmark"
sys.path.insert(0, str(PROJECT_DIR))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "benchmark.bench_settings")

import django  # noqa: E402

django.setup()

from django.conf import settings  # noqa: E402
from django.db import connection  # noqa: E402
from django.test import Client  # noqa: E402
from django.test.utils import CaptureQueriesContext  # noqa: E402

RAW_DIR = BENCH_DIR / "data" / "raw"
manifest = json.loads((BENCH_DIR / "data" / "seed_manifest.json").read_text(encoding="utf-8"))
S0 = manifest["students"][0]
S1 = manifest["students"][1]
S_LAST = manifest["students"][-1]
TEACHER = manifest["demo"]["teacher_session"]
BENCH_EXAM = manifest["bench_exam_slug"]


def make_client(role):
    c = Client()
    if role == "student0":
        c.cookies[settings.SESSION_COOKIE_NAME] = S0["session"]
    elif role == "student1":
        c.cookies[settings.SESSION_COOKIE_NAME] = S1["session"]
    elif role == "student_last":
        c.cookies[settings.SESSION_COOKIE_NAME] = S_LAST["session"]
    elif role == "teacher":
        c.cookies[settings.SESSION_COOKIE_NAME] = TEACHER
    return c


CASES = [
    # key, method, path, role, body
    ("home", "GET", "/", "anon", None),
    ("catalog", "GET", "/exams/", "anon", None),
    ("catalog_search", "GET", "/exams/?q=ریاضی&subject=math&sort=popular", "anon", None),
    ("catalog_q_only", "GET", "/exams/?q=ریاضی", "anon", None),
    ("catalog_subject_only", "GET", "/exams/?subject=math", "anon", None),
    ("catalog_sort_popular", "GET", "/exams/?sort=popular", "anon", None),
    ("catalog_page2", "GET", "/exams/?page=2", "anon", None),
    ("exam_detail", "GET", "/exams/riazi-omomi-2-moshtaq/", "anon", None),
    ("login_page", "GET", "/login/", "anon", None),
    ("register_page", "GET", "/register/", "anon", None),
    ("verify_page", "GET", "/verify/", "anon", None),
    ("sitemap", "GET", "/sitemap.xml", "anon", None),
    ("robots", "GET", "/robots.txt", "anon", None),
    ("healthz", "GET", "/healthz/", "anon", None),
    ("dashboard", "GET", "/dashboard/", "student0", None),
    ("results", "GET", "/results/", "student0", None),
    ("result_detail", "GET", f"/results/{S0['result_attempt']}/", "student0", None),
    ("result_report", "GET", f"/results/{S0['result_attempt']}/report/", "student0", None),
    ("notifications", "GET", "/notifications/", "student0", None),
    ("settings", "GET", "/settings/", "student0", None),
    ("classes_join", "GET", "/classes/join/", "student0", None),
    ("take_exam_bench", "GET", f"/exams/{BENCH_EXAM}/take/", "student0", None),
    ("take_exam_full", "GET", f"/exams/{manifest['full_exam_slug']}/take/", "student1", None),
    ("autosave_delta", "POST", f"/attempts/{S0['bench_attempt']}/autosave/", "student0",
     {"answers": {str(manifest["bench_exam_question_ids"][0]): "o1"}, "client_seq": 100}),
    ("autosave_noop_seq", "POST", f"/attempts/{S0['bench_attempt']}/autosave/", "student0",
     {"answers": {str(manifest["bench_exam_question_ids"][0]): "o1"}, "client_seq": 50}),
    ("submit_attempt", "POST", f"/attempts/{S_LAST['bench_attempt']}/submit/", "student_last", {}),
    ("teacher_dashboard", "GET", "/teacher/", "teacher", None),
    ("teacher_builder", "GET", "/teacher/exams/new/", "teacher", None),
    ("teacher_manage_small", "GET", "/teacher/exams/riazi-omomi-2-moshtaq/manage/", "teacher", None),
    ("teacher_manage_2000", "GET", f"/teacher/exams/{BENCH_EXAM}/manage/", "teacher", None),
    ("teacher_live", "GET", "/teacher/exams/riazi-omomi-2-moshtaq/live/", "teacher", None),
    ("teacher_questions", "GET", "/teacher/questions/", "teacher", None),
    ("teacher_classes", "GET", "/teacher/classes/", "teacher", None),
    ("teacher_print", "GET", "/teacher/exams/riazi-omomi-2-moshtaq/print/", "teacher", None),
    ("teacher_results_csv", "GET", "/teacher/exams/riazi-omomi-2-moshtaq/results.csv", "teacher", None),
]


def normalize(sql):
    s = re.sub(r"'[^']*'", "'?'", sql)
    s = re.sub(r"\b\d+\b", "?", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s[:220]


def run_case(key, method, path, role, body):
    client = make_client(role)
    times, sizes, gz_sizes = [], [], []
    qcount = sql_ms = 0
    queries = []
    status = None
    content_type = ""
    # warm-up (template cache, DB page cache) then 3 measured runs
    for i in range(4):
        t0 = time.perf_counter()
        if method == "GET":
            resp = client.get(path, HTTP_HOST="127.0.0.1")
        else:
            resp = client.post(path, data=json.dumps(body), content_type="application/json", HTTP_HOST="127.0.0.1")
        dt = (time.perf_counter() - t0) * 1000
        status = resp.status_code
        content_type = resp.get("Content-Type", "")
        if i == 0:
            continue
        times.append(dt)
        sizes.append(len(resp.content))
        gz_sizes.append(len(gzip.compress(resp.content)))
        with CaptureQueriesContext(connection) as ctx:
            if method == "GET":
                client.get(path, HTTP_HOST="127.0.0.1")
            else:
                client.post(path, data=json.dumps(body), content_type="application/json", HTTP_HOST="127.0.0.1")
        qcount = len(ctx.captured_queries)
        sql_ms = round(sum(float(q["time"]) for q in ctx.captured_queries) * 1000, 2)
        queries = ctx.captured_queries
    groups = defaultdict(lambda: {"count": 0, "ms": 0.0, "sql": ""})
    for q in queries:
        g = groups[normalize(q["sql"])]
        g["count"] += 1
        g["ms"] += float(q["time"]) * 1000
        g["sql"] = q["sql"][:220]
    top_repeat = sorted(groups.values(), key=lambda g: (-g["count"], -g["ms"]))[:5]
    slowest = sorted(queries, key=lambda q: -float(q["time"]))[:5]
    return {
        "key": key, "method": method, "path": path, "role": role, "status": status, "content_type": content_type,
        "ms_median": round(statistics.median(times), 2), "ms_runs": [round(t, 2) for t in times],
        "bytes": int(statistics.median(sizes)), "gzip_bytes": int(statistics.median(gz_sizes)),
        "queries": qcount, "sql_ms": sql_ms,
        "top_repeat": [{"count": g["count"], "ms": round(g["ms"], 2), "sql": g["sql"]} for g in top_repeat],
        "slowest": [{"ms": round(float(q["time"]) * 1000, 2), "sql": q["sql"][:220]} for q in slowest],
    }


def main():
    results = []
    for key, method, path, role, body in CASES:
        try:
            r = run_case(key, method, path, role, body)
        except Exception as e:  # noqa: BLE001
            r = {"key": key, "method": method, "path": path, "role": role, "error": f"{type(e).__name__}: {str(e)[:300]}"}
        results.append(r)
        if "error" in r:
            print(f"{key:24s} ERROR {r['error']}")
        else:
            print(f"{key:24s} {r['status']} {r['ms_median']:8.2f}ms  {r['bytes']:>9}B gz={r['gzip_bytes']:>7}B  q={r['queries']:>4}  sql={r['sql_ms']:8.2f}ms")
    out = RAW_DIR / "query_profile.json"
    out.write_text(json.dumps({"cases": results}, ensure_ascii=False, indent=1), encoding="utf-8")
    print("saved", out)


if __name__ == "__main__":
    main()
