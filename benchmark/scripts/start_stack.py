"""Start a multi-worker local stack for the S3 benchmark scenario:

    [load generator] -> TCP round-robin proxy :8022 -> N x Waitress (threads) -> SQLite (WAL)

This stands in for `gunicorn -w N --threads M` behind nginx, which is the
normal Linux production shape but cannot run natively on Windows. Each Waitress
process stays below the 512-socket select() limit of Windows.

Usage:
    python benchmark/scripts/start_stack.py --workers 6 --threads 8 --proxy-port 8022
"""

import argparse
import json
import os
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

BENCH_DIR = Path(__file__).resolve().parents[1]
SCRIPTS = BENCH_DIR / "scripts"
LOGS = BENCH_DIR / "data" / "logs"
DB = BENCH_DIR / "bench.sqlite3"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--threads", type=int, default=8)
    parser.add_argument("--base-port", type=int, default=8031)
    parser.add_argument("--proxy-port", type=int, default=8022)
    parser.add_argument("--tx-mode", default="")
    parser.add_argument("--tuned", default="1")
    args = parser.parse_args()

    use_pg = os.environ.get("BENCH_DB_BACKEND", "sqlite").lower() in {"postgres", "postgresql"}
    if use_pg:
        print(f"[stack] database=postgres:{os.environ.get('BENCH_DB_NAME', 'ario_bench')}", flush=True)
        if args.tuned == "1":
            args.tuned = "0"
    else:
        con = sqlite3.connect(str(DB))
        mode = con.execute("PRAGMA journal_mode=WAL").fetchone()[0]
        con.close()
        print(f"[stack] journal_mode={mode}", flush=True)

    env = os.environ.copy()
    env.update({
        "BENCH_PROFILE": "prodlike",
        "DJANGO_SETTINGS_MODULE": "benchmark.bench_settings",
        "BENCH_LOG_LEVEL": "WARNING",
        "BENCH_SQLITE_TUNED": args.tuned,
    })
    if args.tx_mode:
        env["BENCH_TX_MODE"] = args.tx_mode

    procs = []
    ports = []
    for i in range(args.workers):
        port = args.base_port + i
        ports.append(port)
        log = open(LOGS / f"server_{port}.log", "w", encoding="utf-8")
        p = subprocess.Popen(
            [sys.executable, str(SCRIPTS / "serve_waitress.py"), "--port", str(port), "--threads", str(args.threads),
             "--connection-limit", "500", "--backlog", "512", "--channel-timeout", "300"],
            env=env, stdout=log, stderr=subprocess.STDOUT,
        )
        procs.append(p)

    backends = ",".join(f"127.0.0.1:{p}" for p in ports)
    plog = open(LOGS / f"proxy_{args.proxy_port}.log", "w", encoding="utf-8")
    proxy = subprocess.Popen(
        [sys.executable, str(SCRIPTS / "tcp_proxy.py"), "--listen", str(args.proxy_port), "--backends", backends,
         "--stats-file", str(BENCH_DIR / "data" / "raw" / "proxy_stats.json")],
        stdout=plog, stderr=subprocess.STDOUT,
    )
    procs.append(proxy)
    (BENCH_DIR / "data" / "stack_pids.json").write_text(json.dumps({"supervisor": os.getpid(), "workers": [p.pid for p in procs], "proxy_port": args.proxy_port}), encoding="utf-8")
    print(f"[stack] supervisor={os.getpid()} workers={[p.pid for p in procs[:-1]]} proxy={proxy.pid} -> :{args.proxy_port} (tx_mode={args.tx_mode or 'DEFERRED'})", flush=True)
    try:
        while True:
            time.sleep(1)
            if any(p.poll() is not None for p in procs):
                dead = [(i, p.pid, p.poll()) for i, p in enumerate(procs) if p.poll() is not None]
                print(f"[stack] child exited: {dead}", flush=True)
                break
    except KeyboardInterrupt:
        pass
    finally:
        for p in procs:
            if p.poll() is None:
                p.terminate()


if __name__ == "__main__":
    main()
