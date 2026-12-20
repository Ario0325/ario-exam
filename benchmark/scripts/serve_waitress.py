"""Production-like local WSGI server for benchmarks (Waitress, pure Python).

Usage:
    python benchmark/scripts/serve_waitress.py --port 8030 --threads 16

Environment:
    BENCH_PROFILE=prodlike|dev   (passed through to benchmark.bench_settings)
    BENCH_LOG_LEVEL=WARNING
"""

import argparse
import os
import sys
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_DIR))
sys.path.insert(0, str(PROJECT_DIR / "benchmark" / "_vendor"))

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "benchmark.bench_settings")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8030)
    parser.add_argument("--threads", type=int, default=16)
    parser.add_argument("--connection-limit", type=int, default=5000)
    parser.add_argument("--backlog", type=int, default=2048)
    parser.add_argument("--channel-timeout", type=int, default=300)
    args = parser.parse_args()

    from waitress import serve

    from config.wsgi import application

    print(
        f"[waitress] listening on http://{args.host}:{args.port} "
        f"threads={args.threads} connection_limit={args.connection_limit} "
        f"profile={os.environ.get('BENCH_PROFILE', 'prodlike')}",
        flush=True,
    )
    serve(
        application,
        host=args.host,
        port=args.port,
        threads=args.threads,
        connection_limit=args.connection_limit,
        backlog=args.backlog,
        channel_timeout=args.channel_timeout,
        ident="ArioBench",
        clear_untrusted_proxy_headers=True,
    )


if __name__ == "__main__":
    main()
