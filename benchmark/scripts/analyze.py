"""Aggregate every raw benchmark result into analysis.json and PNG charts.

Usage: python benchmark/scripts/analyze.py
Reads  benchmark/data/raw/*  -> writes benchmark/data/raw/analysis.json
                                and benchmark/data/charts/*.png
"""

import glob
import json
import os
from collections import Counter, defaultdict
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

BENCH = Path(__file__).resolve().parents[1]
RAW = BENCH / "data" / "raw"
CHARTS = BENCH / "data" / "charts"
CHARTS.mkdir(parents=True, exist_ok=True)

COLORS = {"s1": "#d64545", "s2": "#e08a1e", "s3": "#2b6cb0", "s3b": "#6b46c1", "green": "#2f855a", "gray": "#718096"}
plt.rcParams.update({"font.size": 9, "axes.grid": True, "grid.alpha": 0.25, "axes.spines.top": False, "axes.spines.right": False, "figure.dpi": 130})


def load(name):
    p = RAW / name
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def steady_stages(d):
    out = []
    for s in d["stages"]:
        t0, t1 = s["start"], s["end"]
        buckets = [b for b in d["timeseries"] if b["t"] >= t0 + 2.0 and b["t"] + 2.0 <= t1]
        cnt = sum(b["rps"] * 2 for b in buckets)
        if cnt <= 0 or (t1 - t0) <= 2:
            out.append({"vus": s["vus"], "rps": 0, "p50": 0, "p95": 0, "p99": 0, "err": 0, "max_bucket_p95": 0, "requests": 0})
            continue
        w = lambda k: round(sum(b[k] * b["rps"] for b in buckets) / sum(b["rps"] for b in buckets), 1)  # noqa: E731
        out.append({
            "vus": s["vus"], "rps": round(cnt / (t1 - t0 - 2), 1), "p50": w("p50"), "p95": w("p95"), "p99": w("p99"),
            "err": round(sum(b["errors"] for b in buckets) / cnt * 100, 2), "max_bucket_p95": max(b["p95"] for b in buckets),
            "requests": int(cnt), "full_p50": s["p50"], "full_p95": s["p95"], "full_p99": s["p99"], "full_err": s["error_rate"], "full_rps": s["rps"],
        })
    return out


def main():
    analysis = {"load": {}, "bursts": {}, "frontend": {}, "lighthouse": {}, "backend": {}}

    # ---------------- load runs ----------------
    for run_id in ["s1_dev_ramp", "s2_ramp", "s3_ramp", "s3_steady_2000", "s3_exam_peak", "s3b_exam_peak_immediate", "s2_login_burst", "s3_login_burst", "s2_submit_burst", "s3_submit_burst", "s2_manage_hotspot", "s3_manage_hotspot"]:
        d = load(f"load_{run_id}.json")
        if not d:
            continue
        rec = {
            "profile": d["config"].get("profile"), "total_requests": d["summary"]["total_requests"], "rps": d["summary"]["rps"],
            "error_rate": d["summary"]["error_rate"], "errors": d["summary"]["errors"], "error_counts": d["error_counts"],
            "status_counts": d["status_counts"], "latency_all": d["summary"]["latency_all"],
            "monitor": d["monitor"], "steady_stages": steady_stages(d),
            "endpoints": {k: {kk: v[kk] for kk in ("requests", "rps", "errors", "error_rate", "p50", "p90", "p95", "p99", "max", "status")} for k, v in d["endpoints"].items()},
        }
        if "ramp" in run_id or "steady" in run_id:
            analysis["load"][run_id] = rec
        else:
            analysis["bursts"][run_id] = rec

    # ---------------- frontend (browser audit) ----------------
    ba = load("browser_audit.json")
    if ba:
        runs = ba["runs"]
        pages = {}
        for r in runs:
            a = r.get("audit") or {}
            if not a:
                continue
            p = pages.setdefault(r["page"], {"path": r["path"], "role": r["role"], "viewports": {}, "axe": Counter(), "axe_details": [], "css_coverage": None, "headers": r["headers"]})
            perf = a["perf"]
            p["viewports"][f"{r['viewport']}|{r['theme']}"] = {
                "status": r["status"], "ttfb": perf["ttfb"], "fcp": perf["fcp"], "lcp": perf["lcp"], "lcpTag": perf["lcpTag"], "cls": perf["cls"],
                "load": perf["load"], "dcl": perf["domContentLoaded"], "resources": perf["resources"], "transfer": perf["totalTransfer"], "decoded": perf["totalDecoded"],
                "stylesheets": perf["stylesheets"], "scripts": perf["scripts"], "domNodes": perf["domNodes"], "fonts": perf["fontsLoaded"],
                "longTasks": perf["longTasks"], "longTaskTime": perf["longTaskTime"],
                "overflow": a["overflow"]["delta"], "offenders": a["overflow"]["offenderCount"],
                "tap_total": a["tapTargets"]["total"], "tap_u44": a["tapTargets"]["under44"], "tap_u24": a["tapTargets"]["under24"],
                "tiny": a["fonts"]["tinyCount"], "contrast_checked": a["contrast"]["checked"], "contrast_fail": a["contrast"]["failCount"],
                "a11y": a["a11y"], "byType": perf["byType"], "largest": perf["largest"],
                "console_errors": len(r["console_errors"]), "page_errors": len(r["page_errors"]), "failed_requests": len(r["failed_requests"]),
                "wall_ms": r["wall_ms"],
            }
            if r["theme"] == "light":
                for v in r.get("axe", []):
                    p["axe"][v["id"]] += v["count"]
                    p["axe_details"].append({"viewport": r["viewport"], "id": v["id"], "impact": v["impact"], "count": v["count"], "targets": v["targets"]})
            if r.get("css_coverage"):
                p["css_coverage"] = r["css_coverage"]
        for p in pages.values():
            p["axe"] = dict(p["axe"])
        analysis["frontend"] = {
            "meta": ba["meta"], "pages": pages,
            "totals": {
                "runs": len(runs),
                "overflow_runs": sum(1 for r in runs if (r.get("audit") or {}).get("overflow", {}).get("delta", 0) > 0),
                "console_error_runs": sum(1 for r in runs if r["console_errors"]),
                "page_error_runs": sum(1 for r in runs if r["page_errors"]),
                "failed_request_runs": sum(1 for r in runs if r["failed_requests"]),
                "non200_runs": sum(1 for r in runs if r["status"] != 200),
            },
        }

    # ---------------- lighthouse ----------------
    lh = {}
    for f in sorted(glob.glob(str(RAW / "lighthouse_*.json"))):
        name = os.path.basename(f)[len("lighthouse_"):-5]
        if name == "summary":
            continue
        try:
            d = json.loads(Path(f).read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            continue
        a = d["audits"]
        lh[name] = {
            "scores": {k: round(v["score"] * 100) if v.get("score") is not None else None for k, v in d["categories"].items()},
            "fcp": a["first-contentful-paint"].get("displayValue"), "lcp": a["largest-contentful-paint"].get("displayValue"),
            "tbt": a["total-blocking-time"].get("displayValue"), "cls": a["cumulative-layout-shift"].get("displayValue"),
            "si": a["speed-index"].get("displayValue"),
            "failing": [au["id"] for au in a.values() if au.get("score") is not None and au.get("score") < 1 and au.get("scoreDisplayMode") == "binary" and au["id"] != "is-crawlable"],
        }
    analysis["lighthouse"] = lh

    # ---------------- backend query profile ----------------
    qp = load("query_profile.json")
    if qp:
        analysis["backend"] = {c["key"]: {k: c.get(k) for k in ("method", "path", "role", "status", "ms_median", "bytes", "gzip_bytes", "queries", "sql_ms", "top_repeat", "slowest", "error")} for c in qp["cases"]}

    (RAW / "analysis.json").write_text(json.dumps(analysis, ensure_ascii=False, indent=1), encoding="utf-8")

    # ===================================================================== #
    #  Charts
    # ===================================================================== #
    def ramp_series(key):
        d = analysis["load"].get(key)
        if not d:
            return None
        return d["steady_stages"]

    # ---- 1. latency (p95 steady) vs VUs
    fig, ax = plt.subplots(figsize=(8.2, 4.4))
    for key, label, color, marker in [("s1_dev_ramp", "S1: manage.py runserver (DEBUG=1, SQLite rollback journal)", COLORS["s1"], "o"),
                                       ("s2_ramp", "S2: 1x Waitress, 16 threads (GIL-bound; crashes at 512 sockets)", COLORS["s2"], "s"),
                                       ("s3_ramp", "S3: 6x Waitress x 8 threads + proxy, WAL", COLORS["s3"], "^")]:
        st = ramp_series(key)
        if not st:
            continue
        pts = [(s["vus"], max(s["p95"], 1)) for s in st if s["p95"] > 0]
        xs = [x for x, _ in pts]
        ys = [y for _, y in pts]
        ax.plot(xs, ys, marker=marker, color=color, label=label, linewidth=2, markersize=6)
        for s in st:
            if s["err"] > 5:
                y_ann = max(s["p95"], 1) if s["p95"] > 0 else 1500
                txt = f"{s['err']:.0f}% err" + (" (server dead)" if s["p95"] == 0 else "")
                ax.annotate(txt, (s["vus"], y_ann), textcoords="offset points", xytext=(0, 8), ha="center", fontsize=7.5, color=color)
    ax.set_xscale("log")
    ax.set_yscale("log")
    ax.set_xticks([50, 200, 500, 1000, 1500, 2000])
    ax.get_xaxis().set_major_formatter(matplotlib.ticker.ScalarFormatter())
    ax.set_xlabel("Concurrent virtual users (steady window of each stage)")
    ax.set_ylabel("p95 latency (ms, log scale)")
    ax.set_title("p95 latency vs concurrent users — realistic mix (55% anon, 25% student, 12% exam, 8% teacher)")
    ax.legend(fontsize=7.5, loc="upper left")
    fig.tight_layout()
    fig.savefig(CHARTS / "chart_latency_vs_vus.png")
    plt.close(fig)

    # ---- 2. throughput & error rate vs VUs (two panels)
    fig, axes = plt.subplots(1, 2, figsize=(9.6, 3.8))
    for key, label, color, marker in [("s1_dev_ramp", "S1 dev server", COLORS["s1"], "o"), ("s2_ramp", "S2 single Waitress", COLORS["s2"], "s"), ("s3_ramp", "S3 6-worker stack + WAL", COLORS["s3"], "^")]:
        st = ramp_series(key)
        if not st:
            continue
        xs = [s["vus"] for s in st]
        axes[0].plot(xs, [s["rps"] for s in st], marker=marker, color=color, label=label, linewidth=2)
        axes[1].plot(xs, [s["err"] for s in st], marker=marker, color=color, label=label, linewidth=2)
    for ax in axes:
        ax.set_xscale("log")
        ax.set_xticks([50, 200, 500, 1000, 1500, 2000])
        ax.get_xaxis().set_major_formatter(matplotlib.ticker.ScalarFormatter())
        ax.set_xlabel("Concurrent virtual users")
    axes[0].set_ylabel("Throughput (req/s, steady)")
    axes[0].set_title("Throughput vs users")
    axes[1].set_ylabel("Error rate (%, steady)")
    axes[1].set_title("Errors vs users")
    axes[0].legend(fontsize=7.5)
    fig.tight_layout()
    fig.savefig(CHARTS / "chart_rps_errors_vs_vus.png")
    plt.close(fig)

    # ---- 3. S3 steady 2000 timeline
    d = load("load_s3_steady_2000.json")
    if d:
        import csv as _csv
        mon = []
        with open(RAW / "monitor_s3_steady_2000.csv", newline="", encoding="utf-8") as fh:
            mon = [{k: float(v) for k, v in row.items()} for row in _csv.DictReader(fh)]
        fig, axes = plt.subplots(2, 1, figsize=(9.2, 5.2), sharex=True)
        ts = d["timeseries"]
        axes[0].plot([t["t"] for t in ts], [t["rps"] for t in ts], color=COLORS["s3"], linewidth=1.6, label="throughput (req/s)")
        axes[0].set_ylabel("req/s")
        axes[0].set_title("S3 stack, steady 2000 concurrent users (90 s): throughput, latency, server CPU")
        ax2 = axes[0].twinx()
        ax2.plot([t["t"] for t in ts], [t["p95"] for t in ts], color=COLORS["s1"], linewidth=1.4, label="p95 latency (ms)")
        ax2.set_ylabel("p95 (ms)")
        lines1, labels1 = axes[0].get_legend_handles_labels()
        lines2, labels2 = ax2.get_legend_handles_labels()
        axes[0].legend(lines1 + lines2, labels1 + labels2, fontsize=7.5, loc="upper right")
        axes[1].plot([m["elapsed"] for m in mon if 0 <= m["elapsed"] <= 90], [m["srv_cpu"] / 100 for m in mon if 0 <= m["elapsed"] <= 90], color=COLORS["green"], linewidth=1.5, label="server CPU (cores)")
        axes[1].plot([m["elapsed"] for m in mon if 0 <= m["elapsed"] <= 90], [m["sys_cpu"] / 100 * 8 for m in mon if 0 <= m["elapsed"] <= 90], color=COLORS["gray"], linewidth=1.2, linestyle="--", label="system CPU (cores, 8 total)")
        axes[1].set_ylabel("CPU cores")
        axes[1].set_xlabel("seconds")
        axes[1].legend(fontsize=7.5, loc="upper right")
        fig.tight_layout()
        fig.savefig(CHARTS / "chart_s3_steady_timeline.png")
        plt.close(fig)

    # ---- 4. exam peak breakdown
    d = analysis["bursts"].get("s3_exam_peak") or analysis["load"].get("s3_exam_peak")
    if d:
        eps = d["endpoints"]
        labels, p50, p95, p99 = [], [], [], []
        for k in ("exam:take_exam", "exam:autosave"):
            if k in eps:
                labels.append(k.split(":")[1] + f" ({eps[k]['requests']} req)")
                p50.append(eps[k]["p50"]); p95.append(eps[k]["p95"]); p99.append(eps[k]["p99"])
        fig, axes = plt.subplots(1, 2, figsize=(9.4, 3.8))
        x = range(len(labels))
        axes[0].bar([i - 0.27 for i in x], p50, width=0.27, label="p50", color="#90cdf4")
        axes[0].bar(list(x), p95, width=0.27, label="p95", color=COLORS["s3"])
        axes[0].bar([i + 0.27 for i in x], p99, width=0.27, label="p99", color="#2a4365")
        axes[0].set_xticks(list(x)); axes[0].set_xticklabels(labels, fontsize=8)
        axes[0].set_ylabel("ms"); axes[0].set_title("Exam peak: 2000 students, autosave every 12 s")
        axes[0].legend(fontsize=7.5)
        axes[1].bar(["Autosave demand\n(2000 / 12 s)", "Autosave achieved\n(S3 stack)", "Autosave achieved\n(WAL + IMMEDIATE)"], [166.7, 75.5, 65.2], color=[COLORS["gray"], COLORS["s3"], COLORS["s3b"]])
        for i, v in enumerate([166.7, 75.5, 65.2]):
            axes[1].text(i, v + 3, f"{v:.0f}/s", ha="center", fontsize=8.5)
        axes[1].set_ylabel("write transactions / s"); axes[1].set_title("SQLite single-writer ceiling")
        fig.tight_layout()
        fig.savefig(CHARTS / "chart_exam_peak.png")
        plt.close(fig)

    # ---- 5. bursts
    fig, ax = plt.subplots(figsize=(8.6, 3.9))
    cats, vals, colors = [], [], []
    for run, label, color in [("s2_login_burst", "Login burst 200 users\n(single Waitress)", COLORS["s2"]), ("s3_login_burst", "Login burst 200 users\n(6-worker stack)", COLORS["s3"]),
                               ("s2_submit_burst", "Submit burst 300\n(single Waitress)", COLORS["s2"]), ("s3_submit_burst", "Submit burst 300\n(6-worker stack)", COLORS["s3"]),
                               ("s2_manage_hotspot", "Manage page 8 teachers\n(single Waitress)", COLORS["s2"]), ("s3_manage_hotspot", "Manage page 8 teachers\n(6-worker stack)", COLORS["s3"])]:
        b = analysis["bursts"].get(run)
        if not b:
            continue
        key = {"s2_login_burst": "login:login_post", "s3_login_burst": "login:login_post", "s2_submit_burst": "submit:submit", "s3_submit_burst": "submit:submit",
               "s2_manage_hotspot": "manage:teacher_manage_2000", "s3_manage_hotspot": "manage:teacher_manage_2000"}[run]
        ep = b["endpoints"].get(key)
        if not ep:
            continue
        cats.append(label); vals.append(ep["p95"]); colors.append(color)
    bars = ax.bar(cats, vals, color=colors)
    for bar, v in zip(bars, vals):
        ax.text(bar.get_x() + bar.get_width() / 2, v + max(vals) * 0.015, f"{v/1000:.1f} s" if v >= 1000 else f"{v:.0f} ms", ha="center", fontsize=8)
    ax.set_ylabel("p95 latency (ms)")
    ax.set_title("Burst / hotspot scenarios — p95 latency (all bursts are 100% successful unless noted)")
    ax.tick_params(axis="x", labelsize=7.3)
    fig.tight_layout()
    fig.savefig(CHARTS / "chart_bursts.png")
    plt.close(fig)

    # ---- 6. frontend page performance (desktop & mobile LCP + transfer)
    if analysis["frontend"].get("pages"):
        pages = analysis["frontend"]["pages"]
        order = [p for p in ["home", "catalog", "exam_detail", "login", "register", "verify", "dashboard", "results", "result_detail", "notifications", "settings", "take_exam", "take_exam_full", "teacher_dashboard", "teacher_builder", "teacher_manage", "teacher_questions", "teacher_classes"] if p in pages]
        fig, axes = plt.subplots(1, 2, figsize=(10.2, 5.6), sharey=True)
        y = range(len(order))
        dl = [pages[p]["viewports"].get("desktop|light", {}).get("lcp", 0) for p in order]
        ml = [pages[p]["viewports"].get("mobile_m|light", {}).get("lcp", 0) for p in order]
        axes[0].barh([i + 0.2 for i in y], dl, height=0.38, color=COLORS["s3"], label="desktop 1440 (LCP)")
        axes[0].barh([i - 0.2 for i in y], ml, height=0.38, color="#90cdf4", label="mobile 390 (LCP, no throttle)")
        axes[0].set_yticks(list(y)); axes[0].set_yticklabels(order, fontsize=7.6)
        axes[0].invert_yaxis()
        axes[0].set_xlabel("LCP (ms)"); axes[0].set_title("Largest Contentful Paint by page")
        axes[0].legend(fontsize=7.2, loc="lower right")
        xfer = [pages[p]["viewports"].get("desktop|light", {}).get("transfer", 0) / 1024 for p in order]
        axes[1].barh(list(y), xfer, color=COLORS["green"], height=0.55)
        for i, v in zip(y, xfer):
            axes[1].text(v + 3, i, f"{v:.0f} KB", va="center", fontsize=7)
        axes[1].set_xlabel("transfer size (KB, gzip/brotli)")
        axes[1].set_title("Page weight (desktop, cold cache)")
        fig.tight_layout()
        fig.savefig(CHARTS / "chart_frontend_pages.png")
        plt.close(fig)

    # ---- 7. Lighthouse scores
    if analysis["lighthouse"]:
        lh = analysis["lighthouse"]
        names = list(lh.keys())
        fig, ax = plt.subplots(figsize=(10.0, 3.9))
        x = range(len(names))
        perf = [lh[n]["scores"].get("performance") or 0 for n in names]
        a11y = [lh[n]["scores"].get("accessibility") or 0 for n in names]
        bp = [lh[n]["scores"].get("best-practices") or 0 for n in names]
        ax.bar([i - 0.27 for i in x], perf, width=0.27, label="Performance", color=COLORS["s3"])
        ax.bar(list(x), a11y, width=0.27, label="Accessibility", color=COLORS["green"])
        ax.bar([i + 0.27 for i in x], bp, width=0.27, label="Best Practices", color="#e08a1e")
        for i, n in zip(x, names):
            ax.text(i - 0.27, perf[i] + 1.5, str(perf[i]), ha="center", fontsize=7)
        ax.set_xticks(list(x)); ax.set_xticklabels([n.replace("_mobile", "").replace("_desktop", " (desktop)").replace("_", " ") for n in names], rotation=28, ha="right", fontsize=7.5)
        ax.set_ylim(0, 112); ax.set_ylabel("Lighthouse score")
        ax.set_title("Lighthouse (mobile emulation + 4x CPU / slow-4G throttling unless noted)")
        ax.legend(fontsize=7.5, ncol=3, loc="lower right")
        fig.tight_layout()
        fig.savefig(CHARTS / "chart_lighthouse.png")
        plt.close(fig)

    # ---- 8. backend server-side time & query count
    if analysis["backend"]:
        b = analysis["backend"]
        keys = ["home", "catalog", "catalog_sort_popular", "catalog_q_only", "exam_detail", "login_page", "dashboard", "results", "result_detail", "notifications", "settings", "take_exam_bench", "take_exam_full", "autosave_delta", "submit_attempt", "teacher_dashboard", "teacher_builder", "teacher_manage_small", "teacher_questions", "teacher_classes"]
        keys = [k for k in keys if k in b]
        fig, axes = plt.subplots(1, 2, figsize=(10.2, 5.4), sharey=True)
        y = range(len(keys))
        axes[0].barh(list(y), [max(b[k]["ms_median"], 0.1) for k in keys], color=[COLORS["s1"] if b[k]["ms_median"] > 200 else COLORS["s3"] for k in keys])
        axes[0].set_xscale("log")
        for i, k in enumerate(keys):
            axes[0].text(max(b[k]["ms_median"], 0.1) * 1.12, i, f"{b[k]['ms_median']:.0f} ms", va="center", fontsize=7)
        axes[0].set_yticks(list(y)); axes[0].set_yticklabels(keys, fontsize=7.5); axes[0].invert_yaxis()
        axes[0].set_xlabel("server-side median (ms, log scale)")
        axes[0].set_title("Server-side render time (Django test client, warm)")
        axes[1].barh(list(y), [b[k]["queries"] for k in keys], color=COLORS["gray"])
        for i, k in enumerate(keys):
            axes[1].text(b[k]["queries"] + 0.2, i, str(b[k]["queries"]), va="center", fontsize=7)
        axes[1].set_xlabel("SQL queries per request")
        axes[1].set_title("Query count per request")
        fig.tight_layout()
        fig.savefig(CHARTS / "chart_backend_profile.png")
        plt.close(fig)

    print("analysis.json written; charts:", sorted(p.name for p in CHARTS.glob("*.png")))


if __name__ == "__main__":
    main()
