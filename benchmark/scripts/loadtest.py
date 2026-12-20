"""Async, multi-process load generator + server monitor for the Ario benchmark.

Master mode:
    python benchmark/scripts/loadtest.py --profile mix --vus 2000 --duration 120 ...
    python benchmark/scripts/loadtest.py --config benchmark/data/load_configs/xxx.json

Worker mode (internal):
    python benchmark/scripts/loadtest.py --worker <config.json>

The generator simulates virtual users (closed loop with think time) that:
  * browse public pages anonymously,
  * browse the student panel (dashboard, results, notifications, settings),
  * take an exam (GET runner + periodic JSON autosave POST with CSRF),
  * browse teacher pages,
  * or run one-shot flows: login burst, submit burst, teacher manage hotspot.

Every request is recorded (start time, VU, scenario, endpoint, status, latency,
bytes, error) and aggregated per stage, endpoint and 2-second time bucket.
Server CPU/RAM/threads are sampled with psutil while the test runs.

AI endpoints are never called.
"""

import argparse
import asyncio
import csv
import json
import os
import random
import statistics
import subprocess
import sys
import threading
import time
from collections import Counter, defaultdict
from pathlib import Path

BENCH_DIR = Path(__file__).resolve().parents[1]
_VENDOR = BENCH_DIR / "_vendor"
if str(_VENDOR) not in sys.path:
    sys.path.insert(0, str(_VENDOR))
DATA_DIR = BENCH_DIR / "data"
RAW_DIR = DATA_DIR / "raw"
LOG_DIR = DATA_DIR / "logs"
MANIFEST_PATH = Path(os.environ.get("BENCH_MANIFEST", str(DATA_DIR / "seed_manifest.json")))

PUBLIC_SLUGS = [
    "barname-nevisi-pishrafte-python",
    "fizik-2",
    "mabani-hoosh-masnooei",
    "zaban-english-teknik",
]
BENCH_EXAM_SLUG = "benchmark-exam-2000"
MANAGE_PATH = "/teacher/exams/riazi-omomi-2-moshtaq/manage/"
BENCH_PASSWORD = "BenchPass1404!"


# --------------------------------------------------------------------------- #
#  Worker
# --------------------------------------------------------------------------- #
class Recorder:
    __slots__ = ("rows",)

    def __init__(self):
        self.rows = []

    def add(self, ts, gid, kind, endpoint, status, lat, nbytes, err):
        self.rows.append((round(ts, 3), gid, kind, endpoint, status, round(lat, 2), nbytes, err or ""))


async def http_req(session, method, url, *, headers=None, data=None, json_body=None, allow_redirects=True, timeout=None):
    t0 = time.perf_counter()
    ts = time.time()
    try:
        kwargs = {"headers": headers, "allow_redirects": allow_redirects}
        if data is not None:
            kwargs["data"] = data
        if json_body is not None:
            kwargs["json"] = json_body
        if timeout is not None:
            kwargs["timeout"] = timeout
        async with session.request(method, url, **kwargs) as resp:
            body = await resp.read()
            return ts, resp.status, (time.perf_counter() - t0) * 1000.0, len(body), "", resp
    except asyncio.TimeoutError:
        return ts, 0, (time.perf_counter() - t0) * 1000.0, 0, "timeout", None
    except asyncio.CancelledError:
        raise
    except Exception as exc:  # noqa: BLE001
        return ts, 0, (time.perf_counter() - t0) * 1000.0, 0, type(exc).__name__, None


async def fetch_csrf(session, base_url):
    _, _, _, _, _, resp = await http_req(session, "GET", base_url + "/login/")
    if resp is not None:
        cookie = resp.cookies.get("csrftoken")
        if cookie is not None:
            return cookie.value
    return ""


class Ctx:
    pass


async def run_worker(cfg_path):
    cfg = json.loads(Path(cfg_path).read_text(encoding="utf-8"))
    manifest = json.loads(Path(cfg["manifest_path"]).read_text(encoding="utf-8"))
    base_url = cfg["base_url"]
    worker_index = cfg["worker_index"]
    num_workers = cfg["num_workers"]
    stages = cfg["stages"]
    total_vus = max(s["vus"] for s in stages)
    start_epoch = cfg["start_epoch"]
    total_duration = cfg["total_duration"]
    end_epoch = start_epoch + total_duration
    think_scale = cfg.get("think_scale", 1.0)
    students = manifest["students"]
    teacher_session = manifest["demo"]["teacher_session"]
    teacher2_session = manifest["teacher"]["session"]
    bench_qids = manifest["bench_exam_question_ids"]

    ctx = Ctx()
    ctx.base_url = base_url
    ctx.manifest = manifest
    ctx.think_scale = think_scale
    ctx.slugs = cfg.get("slugs") or PUBLIC_SLUGS
    ctx.bench_qids = bench_qids
    ctx.teacher_session = teacher_session
    ctx.teacher2_session = teacher2_session
    ctx.manage_session = manifest["demo"]["teacher_session"]
    ctx.autosave_interval = float(cfg.get("autosave_interval", 12.0))
    ctx.submit_base = int(cfg.get("submit_base", 1500))
    ctx.start_spread = float(cfg.get("start_spread", 0.0))

    # kind per VU id (cumulative ranges)
    kinds = []
    for item in cfg["assignments"]:
        kinds.extend([item["kind"]] * item["count"])
    assert len(kinds) >= total_vus, (len(kinds), total_vus)
    # shuffle deterministically so every ramp stage gets the same kind mix
    random.Random(42).shuffle(kinds)

    rec = Recorder()
    timeout = aiohttp_timeout(cfg.get("request_timeout", 90))
    connector = aiohttp_connector(total_vus)

    import aiohttp  # local import so master mode does not need it

    async with aiohttp.ClientSession(connector=connector, timeout=timeout, auto_decompress=False) as session:
        csrf = await fetch_csrf(session, base_url)
        ctx.csrf = csrf
        # tiny warm-up so template caches / bytecode are hot before the clock starts
        await http_req(session, "GET", base_url + "/", headers={"Accept-Encoding": "gzip"})
        await http_req(session, "GET", base_url + "/exams/", headers={"Accept-Encoding": "gzip"})

        tasks = []
        for gid in range(worker_index, total_vus, num_workers):
            # VU is active from the first stage whose target includes it
            start_offset = None
            for st in stages:
                if gid < st["vus"]:
                    start_offset = st["start"]
                    break
            if start_offset is None:
                continue
            tasks.append(asyncio.create_task(run_vu(gid, kinds[gid], start_epoch + start_offset, end_epoch, ctx, session, rec)))
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

    out = Path(cfg["out_path"])
    out.write_text(json.dumps({"rows": rec.rows}), encoding="utf-8")
    return 0


def aiohttp_timeout(total):
    import aiohttp

    return aiohttp.ClientTimeout(total=total, connect=20, sock_read=total)


def aiohttp_connector(limit):
    import aiohttp

    return aiohttp.TCPConnector(limit=0, limit_per_host=0, ttl_dns_cache=600, keepalive_timeout=90, enable_cleanup_closed=True)


def cookie_for(session_key, csrf=""):
    c = f"sessionid={session_key}"
    if csrf:
        c = f"csrftoken={csrf}; " + c
    return c


async def run_vu(gid, kind, t_start, end_epoch, ctx, session, rec):
    if ctx.start_spread > 0:
        t_start += random.Random(gid * 7919 + 13).uniform(0.0, ctx.start_spread)
    now = time.time()
    if t_start > now:
        await asyncio.sleep(t_start - now)
    if time.time() >= end_epoch:
        return
    rnd = random.Random(1000003 * (gid + 7) + 17)
    try:
        if kind == "anon":
            await vu_anon(gid, rnd, end_epoch, ctx, session, rec)
        elif kind == "student":
            await vu_student(gid, rnd, end_epoch, ctx, session, rec)
        elif kind == "exam":
            await vu_exam(gid, rnd, end_epoch, ctx, session, rec)
        elif kind == "teacher":
            await vu_teacher(gid, rnd, end_epoch, ctx, session, rec)
        elif kind == "login":
            await vu_login(gid, ctx, session, rec)
        elif kind == "submit":
            await vu_submit(gid, ctx, session, rec)
        elif kind == "manage":
            await vu_manage(gid, rnd, end_epoch, ctx, session, rec)
    except asyncio.CancelledError:
        raise
    except Exception as exc:  # noqa: BLE001
        rec.add(time.time(), gid, kind, "vu_crash", 0, 0, 0, f"{type(exc).__name__}: {str(exc)[:80]}")


async def get_page(ctx, session, rec, gid, kind, endpoint, path, cookie="", allow_redirects=True):
    headers = {"Accept-Encoding": "gzip"}
    if cookie:
        headers["Cookie"] = cookie
    ts, status, lat, n, err, resp = await http_req(session, "GET", ctx.base_url + path, headers=headers, allow_redirects=allow_redirects)
    rec.add(ts, gid, kind, endpoint, status, lat, n, err)
    return status, lat, resp


async def vu_anon(gid, rnd, end_epoch, ctx, session, rec):
    t = ctx.think_scale
    while time.time() < end_epoch:
        seq = rnd.choice([
            [("home", "/"), ("catalog", "/exams/"), ("exam_detail", f"/exams/{rnd.choice(ctx.slugs)}/")],
            [("catalog", "/exams/"), ("exam_detail", f"/exams/{rnd.choice(ctx.slugs)}/")],
            [("home", "/"), ("catalog", "/exams/")],
            [("exam_detail", f"/exams/{rnd.choice(ctx.slugs)}/")],
            [("home", "/"), ("login_page", "/login/")],
            [("verify_page", "/verify/")],
            [("home", "/")],
            [("catalog", "/exams/"), ("exam_detail", f"/exams/{rnd.choice(ctx.slugs)}/"), ("register_page", "/register/")],
        ])
        for ep, path in seq:
            if time.time() >= end_epoch:
                break
            await get_page(ctx, session, rec, gid, "anon", ep, path)
            await asyncio.sleep(rnd.uniform(2.0, 5.5) * t)
        await asyncio.sleep(rnd.uniform(2.5, 7.0) * t)


async def vu_student(gid, rnd, end_epoch, ctx, session, rec):
    t = ctx.think_scale
    student = ctx.manifest["students"][gid % 2000]
    cookie = cookie_for(student["session"])
    result_url = f"/results/{student['result_attempt']}/"
    pool = [
        ("dashboard", "/dashboard/"),
        ("results", "/results/"),
        ("result_detail", result_url),
        ("notifications", "/notifications/"),
        ("settings", "/settings/"),
        ("catalog", "/exams/"),
        ("exam_detail", f"/exams/{rnd.choice(ctx.slugs)}/"),
        ("take_exam", f"/exams/{BENCH_EXAM_SLUG}/take/"),
        ("classes_join", "/classes/join/"),
    ]
    weights = [0.2, 0.14, 0.16, 0.1, 0.08, 0.1, 0.12, 0.05, 0.05]
    while time.time() < end_epoch:
        chosen = rnd.choices(pool, weights=weights, k=rnd.randint(3, 4))
        for ep, path in chosen:
            if time.time() >= end_epoch:
                break
            await get_page(ctx, session, rec, gid, "student", ep, path, cookie=cookie)
            await asyncio.sleep(rnd.uniform(2.5, 6.5) * t)
        await asyncio.sleep(rnd.uniform(3.0, 8.0) * t)


async def vu_exam(gid, rnd, end_epoch, ctx, session, rec):
    t = ctx.think_scale
    student = ctx.manifest["students"][gid % 2000]
    cookie = cookie_for(student["session"], ctx.csrf)
    headers = {
        "Accept-Encoding": "gzip",
        "Cookie": cookie,
        "X-CSRFToken": ctx.csrf,
        "Content-Type": "application/json",
        "Referer": ctx.base_url + f"/exams/{BENCH_EXAM_SLUG}/take/",
    }
    await get_page(ctx, session, rec, gid, "exam", "take_exam", f"/exams/{BENCH_EXAM_SLUG}/take/", cookie=cookie)
    interval = ctx.autosave_interval
    seq = 0
    qids = ctx.bench_qids
    while time.time() < end_epoch:
        await asyncio.sleep(rnd.uniform(interval * 0.8, interval * 1.2) * t)
        if time.time() >= end_epoch:
            break
        seq += 1
        qid = qids[(seq + gid) % len(qids)]
        body = {"answers": {str(qid): rnd.choice(["o1", "o2", "o3", "o4"])}, "client_seq": seq}
        ts, status, lat, n, err, resp = await http_req(
            session, "POST", ctx.base_url + f"/attempts/{student['bench_attempt']}/autosave/",
            headers=headers, json_body=body, allow_redirects=False,
        )
        rec.add(ts, gid, "exam", "autosave", status, lat, n, err)


async def vu_teacher(gid, rnd, end_epoch, ctx, session, rec):
    t = ctx.think_scale
    cookie = cookie_for(ctx.teacher_session)
    # NOTE: the 2000-participant manage page costs ~6s CPU per view and is
    # benchmarked separately (profile "manage"); it is excluded from the mix.
    pool = [
        ("teacher_dashboard", "/teacher/"),
        ("teacher_live", "/teacher/exams/riazi-omomi-2-moshtaq/live/"),
        ("teacher_questions", "/teacher/questions/"),
        ("teacher_classes", "/teacher/classes/"),
        ("teacher_builder", "/teacher/exams/new/"),
        ("teacher_print", "/teacher/exams/riazi-omomi-2-moshtaq/print/"),
    ]
    weights = [0.32, 0.22, 0.16, 0.12, 0.12, 0.06]
    while time.time() < end_epoch:
        chosen = rnd.choices(pool, weights=weights, k=rnd.randint(2, 3))
        for ep, path in chosen:
            if time.time() >= end_epoch:
                break
            await get_page(ctx, session, rec, gid, "teacher", ep, path, cookie=cookie)
            await asyncio.sleep(rnd.uniform(3.0, 7.0) * t)
        await asyncio.sleep(rnd.uniform(3.0, 8.0) * t)


async def vu_login(gid, ctx, session, rec):
    student = ctx.manifest["students"][gid % 2000]
    email = student["email"]
    ts, status, lat, n, err, resp = await http_req(session, "GET", ctx.base_url + "/login/", headers={"Accept-Encoding": "gzip"})
    rec.add(ts, gid, "login", "login_page", status, lat, n, err)
    token = ""
    if resp is not None and resp.cookies.get("csrftoken") is not None:
        token = resp.cookies.get("csrftoken").value
    form = {"email": email, "password": BENCH_PASSWORD, "csrfmiddlewaretoken": token}
    headers = {"Cookie": f"csrftoken={token}", "Content-Type": "application/x-www-form-urlencoded", "Referer": ctx.base_url + "/login/"}
    ts, status, lat, n, err, resp = await http_req(session, "POST", ctx.base_url + "/login/", headers=headers, data=form, allow_redirects=False)
    rec.add(ts, gid, "login", "login_post", status, lat, n, err)
    sid = ""
    if resp is not None and resp.cookies.get("sessionid") is not None:
        sid = resp.cookies.get("sessionid").value
    if sid:
        ts, status, lat, n, err, resp = await http_req(
            session, "GET", ctx.base_url + "/dashboard/", headers={"Cookie": cookie_for(sid), "Accept-Encoding": "gzip"}, allow_redirects=False
        )
        rec.add(ts, gid, "login", "post_login_dashboard", status, lat, n, err)


async def vu_submit(gid, ctx, session, rec):
    idx = (ctx.submit_base + gid) % 2000
    student = ctx.manifest["students"][idx]
    cookie = cookie_for(student["session"], ctx.csrf)
    headers = {"Cookie": cookie, "X-CSRFToken": ctx.csrf, "Content-Type": "application/json", "Referer": ctx.base_url + "/dashboard/"}
    ts, status, lat, n, err, resp = await http_req(
        session, "POST", ctx.base_url + f"/attempts/{student['bench_attempt']}/submit/",
        headers=headers, json_body={}, allow_redirects=False,
    )
    rec.add(ts, gid, "submit", "submit", status, lat, n, err)
    if status == 200 and resp is not None:
        try:
            body = await resp.read()
            payload = json.loads(body.decode("utf-8"))
            url = payload.get("result_url")
        except Exception:  # noqa: BLE001
            url = None
        if url:
            ts, status, lat, n, err, _ = await http_req(
                session, "GET", ctx.base_url + url, headers={"Cookie": cookie, "Accept-Encoding": "gzip"}, allow_redirects=False
            )
            rec.add(ts, gid, "submit", "result_after_submit", status, lat, n, err)


async def vu_manage(gid, rnd, end_epoch, ctx, session, rec):
    cookie = cookie_for(ctx.manage_session)
    while time.time() < end_epoch:
        await get_page(ctx, session, rec, gid, "manage", "teacher_manage_2000", MANAGE_PATH, cookie=cookie)
        await asyncio.sleep(rnd.uniform(0.5, 1.5))
        if time.time() >= end_epoch:
            break


# --------------------------------------------------------------------------- #
#  Monitor
# --------------------------------------------------------------------------- #
def find_pid_by_port(port):
    import psutil

    for conn in psutil.net_connections(kind="tcp"):
        if conn.laddr and conn.laddr.port == port and conn.status == psutil.CONN_LISTEN and conn.pid:
            return conn.pid
    return None


def monitor_loop(stop_event, server_pid, csv_path, interval=1.0, start_epoch=None):
    import psutil

    psutil.cpu_percent(interval=None)
    me = psutil.Process(os.getpid())
    try:
        srv_root = psutil.Process(server_pid) if server_pid else None
    except Exception:  # noqa: BLE001
        srv_root = None
    cpu_cache = {}

    def tree_stats(root, include_self=True):
        if root is None:
            return 0.0, 0.0, 0, 0
        try:
            procs = ([root] if include_self else []) + root.children(recursive=True)
        except Exception:  # noqa: BLE001
            procs = [root] if include_self else []
        cpu = rss = 0.0
        threads = handles = 0
        for proc in procs:
            try:
                cached = cpu_cache.get(proc.pid)
                if cached is None:
                    proc.cpu_percent(interval=None)  # prime
                    cpu_cache[proc.pid] = proc
                else:
                    cpu += cached.cpu_percent(interval=None) or 0.0
                rss += proc.memory_info().rss / 1e6
                threads += proc.num_threads()
                handles += proc.num_handles()
            except Exception:  # noqa: BLE001
                pass
        return cpu, rss, threads, handles

    t0 = start_epoch if start_epoch is not None else time.time()
    with open(csv_path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(["elapsed", "sys_cpu", "sys_mem_used_mb", "sys_mem_avail_mb", "srv_cpu", "srv_rss_mb", "srv_threads", "srv_handles", "gen_cpu", "gen_rss_mb"])
        while not stop_event.is_set():
            try:
                sys_cpu = psutil.cpu_percent(interval=None)
                vm = psutil.virtual_memory()
                srv_cpu, srv_rss, srv_threads, srv_handles = tree_stats(srv_root, include_self=True)
                gen_cpu, gen_rss, _, _ = tree_stats(me, include_self=False)
                writer.writerow([round(time.time() - t0, 2), round(sys_cpu, 1), round(vm.used / 1e6, 1), round(vm.available / 1e6, 1),
                                 round(srv_cpu, 1), round(srv_rss, 1), srv_threads, srv_handles, round(gen_cpu, 1), round(gen_rss, 1)])
                fh.flush()
            except Exception:  # noqa: BLE001
                pass
            stop_event.wait(interval)


# --------------------------------------------------------------------------- #
#  Stats helpers
# --------------------------------------------------------------------------- #
def percentile(sorted_vals, p):
    if not sorted_vals:
        return 0.0
    k = (len(sorted_vals) - 1) * p
    f = int(k)
    c = min(f + 1, len(sorted_vals) - 1)
    if f == c:
        return float(sorted_vals[f])
    return float(sorted_vals[f] + (sorted_vals[c] - sorted_vals[f]) * (k - f))


def lat_stats(vals):
    if not vals:
        return {"count": 0, "p50": 0, "p90": 0, "p95": 0, "p99": 0, "max": 0, "avg": 0}
    s = sorted(vals)
    return {
        "count": len(s), "p50": round(percentile(s, 0.50), 1), "p90": round(percentile(s, 0.90), 1),
        "p95": round(percentile(s, 0.95), 1), "p99": round(percentile(s, 0.99), 1), "max": round(s[-1], 1),
        "avg": round(sum(s) / len(s), 1),
    }


def is_error(status, err):
    return bool(err) or status == 0 or status >= 500 or status == 429


# --------------------------------------------------------------------------- #
#  Master
# --------------------------------------------------------------------------- #
def build_profile(args):
    """Return dict with stages, assignments, total_duration, extra env."""
    if args.config:
        return json.loads(Path(args.config).read_text(encoding="utf-8"))

    profile = args.profile
    cfg = {
        "profile": profile,
        "base_url": args.base_url.rstrip("/"),
        "think_scale": args.think_scale,
        "request_timeout": args.request_timeout,
        "assignments": [],
        "stages": [],
        "start_spread": args.start_spread,
    }
    if profile == "mix":
        # realistic mix of 2000 concurrent users
        stages_vus = [int(x) for x in args.ramp.split(",")] if args.ramp else [args.vus]
        stage_dur = args.stage_duration
        t = 0
        for v in stages_vus:
            cfg["stages"].append({"vus": v, "start": t, "end": t + stage_dur})
            t += stage_dur
        top = max(stages_vus)
        cfg["total_duration"] = t
        cfg["assignments"] = [
            {"kind": "anon", "count": round(top * 0.55)},
            {"kind": "student", "count": round(top * 0.25)},
            {"kind": "exam", "count": round(top * 0.12)},
            {"kind": "teacher", "count": 0},
        ]
        used = sum(a["count"] for a in cfg["assignments"])
        cfg["assignments"].append({"kind": "teacher", "count": top - used})
    elif profile == "exam":
        cfg["stages"] = [{"vus": args.vus, "start": 0, "end": args.duration}]
        cfg["total_duration"] = args.duration
        cfg["assignments"] = [{"kind": "exam", "count": args.vus}]
        cfg["autosave_interval"] = args.autosave_interval
    elif profile == "login":
        cfg["stages"] = [{"vus": args.vus, "start": 0, "end": args.duration}]
        cfg["total_duration"] = args.duration
        cfg["assignments"] = [{"kind": "login", "count": args.vus}]
    elif profile == "submit":
        cfg["stages"] = [{"vus": args.vus, "start": 0, "end": args.duration}]
        cfg["total_duration"] = args.duration
        cfg["assignments"] = [{"kind": "submit", "count": args.vus}]
        cfg["submit_base"] = args.submit_base
    elif profile == "manage":
        cfg["stages"] = [{"vus": args.vus, "start": 0, "end": args.duration}]
        cfg["total_duration"] = args.duration
        cfg["assignments"] = [{"kind": "manage", "count": args.vus}]
    elif profile == "anon":
        cfg["stages"] = [{"vus": args.vus, "start": 0, "end": args.duration}]
        cfg["total_duration"] = args.duration
        cfg["assignments"] = [{"kind": "anon", "count": args.vus}]
    else:
        raise SystemExit(f"unknown profile {profile}")
    return cfg


def main_master(args):
    cfg = build_profile(args)
    run_id = args.run_id or f"{cfg.get('profile', 'custom')}_{time.strftime('%H%M%S')}"
    cfg["run_id"] = run_id
    cfg["manifest_path"] = str(MANIFEST_PATH)
    cfg["num_workers"] = args.workers
    total_vus = max(s["vus"] for s in cfg["stages"])
    cfg["start_epoch"] = time.time() + 6.0
    cfg_dir = DATA_DIR / "load_configs"
    cfg_dir.mkdir(parents=True, exist_ok=True)
    for w in range(args.workers):
        wcfg = dict(cfg)
        wcfg["worker_index"] = w
        wcfg["out_path"] = str(RAW_DIR / f"load_{run_id}_w{w}.json")
        (cfg_dir / f"{run_id}_w{w}.json").write_text(json.dumps(wcfg), encoding="utf-8")

    server_pid = args.server_pid or find_pid_by_port(args.port)
    mon_path = RAW_DIR / f"monitor_{run_id}.csv"
    stop_event = threading.Event()
    mon_thread = threading.Thread(target=monitor_loop, args=(stop_event, server_pid, mon_path, 1.0, cfg["start_epoch"]), daemon=True)
    mon_thread.start()

    procs = []
    t_launch = time.time()
    for w in range(args.workers):
        log = open(LOG_DIR / f"load_{run_id}_w{w}.log", "w", encoding="utf-8")
        p = subprocess.Popen(
            [sys.executable, str(Path(__file__).resolve()), "--worker", str(cfg_dir / f"{run_id}_w{w}.json")],
            stdout=log, stderr=subprocess.STDOUT,
        )
        procs.append(p)

    start_epoch = cfg["start_epoch"]
    end_epoch = start_epoch + cfg["total_duration"]
    print(f"[load:{run_id}] workers={args.workers} vus={total_vus} duration={cfg['total_duration']}s "
          f"stages={[(s['vus'], s['end'] - s['start']) for s in cfg['stages']]} server_pid={server_pid} "
          f"start_in={start_epoch - time.time():.1f}s", flush=True)
    # progress line every 10s
    while time.time() < end_epoch + 2:
        time.sleep(min(10, max(1, end_epoch + 2 - time.time())))
        elapsed = time.time() - start_epoch
        if elapsed > 0:
            print(f"[load:{run_id}] t={elapsed:5.0f}s / {cfg['total_duration']}s", flush=True)

    # wait for workers to flush (max 90s after end)
    deadline = time.time() + 90
    for p in procs:
        remain = max(0.5, deadline - time.time())
        try:
            p.wait(timeout=remain)
        except subprocess.TimeoutExpired:
            p.kill()
    stop_event.set()
    mon_thread.join(timeout=5)

    rows = []
    missing = []
    for w in range(args.workers):
        p = RAW_DIR / f"load_{run_id}_w{w}.json"
        if p.exists():
            rows.extend(json.loads(p.read_text(encoding="utf-8"))["rows"])
            p.unlink()
        else:
            missing.append(w)
    if missing:
        print(f"[warn] workers without output: {missing}")

    summary = aggregate(rows, cfg, mon_path, server_pid)
    summary["missing_workers"] = missing
    out_path = RAW_DIR / f"load_{run_id}.json"
    out_path.write_text(json.dumps(summary, ensure_ascii=False), encoding="utf-8")
    print_summary(summary)
    print(f"saved {out_path}")


def aggregate(rows, cfg, mon_path, server_pid):
    start_epoch = cfg["start_epoch"]
    end_epoch = start_epoch + cfg["total_duration"]
    rows.sort(key=lambda r: r[0])

    # monitor samples
    mon = []
    if Path(mon_path).exists():
        with open(mon_path, newline="", encoding="utf-8") as fh:
            for row in csv.DictReader(fh):
                mon.append({k: float(v) for k, v in row.items()})

    mon = [m for m in mon if -1.0 <= m["elapsed"] <= cfg["total_duration"] + 3.0]

    # ---- overall
    all_lat = [r[5] for r in rows if not is_error(r[4], r[7])]
    total = len(rows)
    errs = [r for r in rows if is_error(r[4], r[7])]
    dur = cfg["total_duration"]

    # ---- stages
    stages_out = []
    for st in cfg["stages"]:
        t0 = start_epoch + st["start"]
        t1 = start_epoch + st["end"]
        sub = [r for r in rows if t0 <= r[0] < t1]
        ok = [r for r in sub if not is_error(r[4], r[7])]
        er = [r for r in sub if is_error(r[4], r[7])]
        d = st["end"] - st["start"]
        st_stats = lat_stats([r[5] for r in ok])
        st_stats.update({
            "vus": st["vus"], "start": st["start"], "end": st["end"], "duration": d,
            "requests": len(sub), "rps": round(len(sub) / d, 1) if d else 0,
            "errors": len(er), "error_rate": round(len(er) / len(sub) * 100, 2) if sub else 0,
            "timeouts": sum(1 for r in er if r[7] == "timeout"),
            "by_kind": {},
        })
        by_kind = defaultdict(list)
        for r in sub:
            by_kind[r[2]].append(r)
        for kind, krows in by_kind.items():
            kok = [r for r in krows if not is_error(r[4], r[7])]
            st_stats["by_kind"][kind] = {
                "requests": len(krows), "rps": round(len(krows) / d, 1),
                "errors": sum(1 for r in krows if is_error(r[4], r[7])),
                "p50": lat_stats([r[5] for r in kok])["p50"], "p95": lat_stats([r[5] for r in kok])["p95"],
                "p99": lat_stats([r[5] for r in kok])["p99"],
            }
        stages_out.append(st_stats)

    # ---- endpoints
    ep_rows = defaultdict(list)
    for r in rows:
        ep_rows[(r[2], r[3])].append(r)
    endpoints = {}
    for (kind, ep), erows in ep_rows.items():
        ok = [r for r in erows if not is_error(r[4], r[7])]
        st = lat_stats([r[5] for r in ok])
        st.update({
            "kind": kind, "requests": len(erows), "rps": round(len(erows) / dur, 2) if dur else 0,
            "errors": len(erows) - len(ok), "error_rate": round((len(erows) - len(ok)) / len(erows) * 100, 2),
            "avg_bytes": round(sum(r[6] for r in erows) / len(erows), 0) if erows else 0,
            "status": dict(Counter(str(r[4]) for r in erows).most_common(6)),
        })
        endpoints[f"{kind}:{ep}"] = st

    # ---- timeseries (2s buckets)
    bucket = 2.0
    buckets = defaultdict(list)
    for r in rows:
        b = int((r[0] - start_epoch) // bucket)
        if 0 <= b * bucket < dur:
            buckets[b].append(r)
    ts_out = []
    n_buckets = int(dur / bucket)
    for b in range(n_buckets):
        sub = buckets.get(b, [])
        ok = [r for r in sub if not is_error(r[4], r[7])]
        ts_out.append({
            "t": round(b * bucket, 1), "rps": round(len(sub) / bucket, 1),
            "p50": lat_stats([r[5] for r in ok])["p50"], "p95": lat_stats([r[5] for r in ok])["p95"],
            "p99": lat_stats([r[5] for r in ok])["p99"], "errors": len(sub) - len(ok),
        })

    # monitor summary (skip first sample)
    def stat(key, fn="max"):
        vals = [m[key] for m in mon if key in m]
        if not vals:
            return 0
        return round(max(vals) if fn == "max" else sum(vals) / len(vals), 1)

    monitor_summary = {
        "samples": len(mon),
        "sys_cpu_avg": stat("sys_cpu", "avg"), "sys_cpu_max": stat("sys_cpu"),
        "sys_mem_used_max_mb": stat("sys_mem_used_mb"), "sys_mem_avail_min_mb": round(min([m["sys_mem_avail_mb"] for m in mon]), 1) if mon else 0,
        "srv_cpu_avg": stat("srv_cpu", "avg"), "srv_cpu_max": stat("srv_cpu"),
        "srv_rss_max_mb": stat("srv_rss_mb"), "srv_threads_max": int(stat("srv_threads")), "srv_handles_max": int(stat("srv_handles")),
        "gen_cpu_max": stat("gen_cpu"), "gen_rss_max_mb": stat("gen_rss_mb"),
    }

    status_counts = Counter(str(r[4]) for r in rows)
    error_counts = Counter((r[7] or f"HTTP {r[4]}") for r in errs)
    return {
        "run_id": cfg.get("run_id"), "config": cfg, "start_epoch": start_epoch, "end_epoch": end_epoch,
        "server_pid": server_pid,
        "summary": {
            "total_requests": total, "rps": round(total / dur, 1) if dur else 0,
            "errors": len(errs), "error_rate": round(len(errs) / total * 100, 2) if total else 0,
            "latency_ok": lat_stats(all_lat),
            "latency_all": lat_stats([r[5] for r in rows]),
        },
        "stages": stages_out, "endpoints": endpoints, "timeseries": ts_out,
        "monitor": monitor_summary, "status_counts": dict(status_counts.most_common(10)),
        "error_counts": dict(error_counts.most_common(10)),
    }


def print_summary(s):
    print("\n================ SUMMARY", s["run_id"], "================")
    print(f"requests={s['summary']['total_requests']} rps={s['summary']['rps']} errors={s['summary']['errors']} "
          f"({s['summary']['error_rate']}%) p50={s['summary']['latency_ok']['p50']}ms p95={s['summary']['latency_ok']['p95']}ms "
          f"p99={s['summary']['latency_ok']['p99']}ms")
    for st in s["stages"]:
        print(f"  stage vus={st['vus']:>4} dur={st['duration']:>3}s rps={st['rps']:>6} ok={st['requests']-st['errors']:>6} "
              f"err={st['error_rate']:>5}% p50={st['p50']:>7} p95={st['p95']:>8} p99={st['p99']:>8} timeouts={st['timeouts']}")
        for k, v in st["by_kind"].items():
            print(f"      {k:8s} rps={v['rps']:>6} req={v['requests']:>6} err={v['errors']:>4} p95={v['p95']:>8} p99={v['p99']:>8}")
    m = s["monitor"]
    print(f"  monitor: sys_cpu avg={m['sys_cpu_avg']}% max={m['sys_cpu_max']}% | srv_cpu avg={m['srv_cpu_avg']}% max={m['srv_cpu_max']}% "
          f"| srv_rss max={m['srv_rss_max_mb']}MB | threads max={m['srv_threads_max']} | mem_avail_min={m['sys_mem_avail_min_mb']}MB "
          f"| gen_cpu max={m['gen_cpu_max']}%")
    print("  errors:", s["error_counts"])
    print("  status:", s["status_counts"])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--worker", default=None)
    parser.add_argument("--config", default=None)
    parser.add_argument("--profile", default="mix", choices=["mix", "exam", "login", "submit", "manage", "anon"])
    parser.add_argument("--base-url", default="http://127.0.0.1:8021")
    parser.add_argument("--port", type=int, default=8021)
    parser.add_argument("--server-pid", type=int, default=None)
    parser.add_argument("--run-id", default=None)
    parser.add_argument("--vus", type=int, default=2000)
    parser.add_argument("--ramp", default="")
    parser.add_argument("--stage-duration", type=int, default=20)
    parser.add_argument("--duration", type=int, default=120)
    parser.add_argument("--autosave-interval", type=float, default=12.0)
    parser.add_argument("--submit-base", type=int, default=1500)
    parser.add_argument("--start-spread", type=float, default=0.0)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--think-scale", type=float, default=1.0)
    parser.add_argument("--request-timeout", type=float, default=90.0)
    args = parser.parse_args()
    if args.worker:
        sys.exit(asyncio.run(run_worker(args.worker)))
    main_master(args)


if __name__ == "__main__":
    main()
