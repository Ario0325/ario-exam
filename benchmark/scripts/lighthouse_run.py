"""Run Lighthouse (installed under benchmark/tools) for key pages and summarise.

Usage: python benchmark/scripts/lighthouse_run.py [base_url]
Writes benchmark/data/raw/lighthouse_<name>.json and lighthouse_summary.json
"""

import json
import os
import subprocess
import sys
from pathlib import Path

BENCH_DIR = Path(__file__).resolve().parents[1]
RAW_DIR = BENCH_DIR / "data" / "raw"
LH_CLI = BENCH_DIR / "tools" / "node_modules" / "lighthouse" / "cli" / "index.js"
CHROME = "C:/Program Files/Google/Chrome/Application/chrome.exe"
manifest = json.loads((BENCH_DIR / "data" / "seed_manifest.json").read_text(encoding="utf-8"))
S0 = manifest["students"][0]
S1 = manifest["students"][1]
TEACHER = manifest["demo"]["teacher_session"]

PAGES = [
    ("home_mobile", "/", None, ["--preset=perf"]),
    ("home_desktop", "/", None, ["--preset=desktop"]),
    ("catalog_mobile", "/exams/", None, []),
    ("exam_detail_mobile", "/exams/riazi-omomi-2-moshtaq/", None, []),
    ("login_mobile", "/login/", None, []),
    ("dashboard_mobile", "/dashboard/", S0["session"], []),
    ("result_detail_mobile", f"/results/{S0['result_attempt']}/", S0["session"], []),
    ("take_exam_full_mobile", f"/exams/{manifest['full_exam_slug']}/take/", S1["session"], []),
    ("teacher_dashboard_mobile", "/teacher/", TEACHER, []),
    ("teacher_builder_mobile", "/teacher/exams/new/", TEACHER, []),
]


def main():
    base = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8030").rstrip("/")
    env = dict(os.environ, CHROME_PATH=CHROME)
    summary = []
    for name, path, session, extra in PAGES:
        out = RAW_DIR / f"lighthouse_{name}.json"
        cmd = [
            "node", str(LH_CLI), base + path,
            "--output=json", f"--output-path={out}",
            "--only-categories=performance,accessibility,best-practices,seo",
            "--chrome-flags=--headless=new --no-sandbox --disable-gpu --disable-dev-shm-usage",
            "--quiet", *extra,
        ]
        if session:
            cmd.append(f'--extra-headers={{"Cookie": "sessionid={session}"}}')
        print(f"[lighthouse] {name} ...", flush=True)
        res = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=180)
        if res.returncode != 0 or not out.exists():
            print("  FAILED", res.stderr[-400:])
            continue
        data = json.loads(out.read_text(encoding="utf-8"))
        cats = {k: round(v["score"] * 100) if v.get("score") is not None else None for k, v in data["categories"].items()}
        audits = data["audits"]
        def val(aid):
            a = audits.get(aid, {})
            return a.get("displayValue") or a.get("numericValue")
        rec = {
            "name": name, "path": path, "categories": cats,
            "metrics": {
                "fcp": val("first-contentful-paint"), "lcp": val("largest-contentful-paint"),
                "tbt": val("total-blocking-time"), "cls": val("cumulative-layout-shift"),
                "si": val("speed-index"), "tti": val("interactive"),
            },
            "failed_audits": [{"id": a["id"], "title": a["title"], "score": a.get("score"), "display": a.get("displayValue")}
                              for a in audits.values() if a.get("score") is not None and a["score"] < 0.9 and a.get("scoreDisplayMode") in ("binary", "numeric", "metricSavings")][:14],
        }
        summary.append(rec)
        print(f"  scores={cats} metrics={rec['metrics']}", flush=True)
    (RAW_DIR / "lighthouse_summary.json").write_text(json.dumps({"runs": summary}, ensure_ascii=False, indent=1), encoding="utf-8")
    print("saved lighthouse_summary.json")


if __name__ == "__main__":
    main()
