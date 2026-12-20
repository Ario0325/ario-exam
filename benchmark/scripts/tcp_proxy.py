"""Minimal L4 (TCP) round-robin proxy used to put several Waitress worker
processes behind one listening port (a stand-in for gunicorn -w N behind nginx,
which cannot run natively on Windows).

Each client connection is pinned to one backend for its lifetime, so HTTP/1.1
keep-alive works unchanged.

Usage:
    python benchmark/scripts/tcp_proxy.py --listen 8022 --backends 8031,8032,8033,8034,8035,8036
"""

import argparse
import asyncio
import itertools
import time


async def pipe(reader, writer, counter):
    try:
        while True:
            data = await reader.read(65536)
            if not data:
                break
            writer.write(data)
            counter[0] += len(data)
            await writer.drain()
    except (ConnectionError, asyncio.CancelledError, OSError):
        pass
    finally:
        try:
            writer.close()
        except Exception:  # noqa: BLE001
            pass


async def handle(client_reader, client_writer, backends, rr, stats):
    host, port = next(rr)
    try:
        backend_reader, backend_writer = await asyncio.open_connection(host, port)
    except Exception:  # noqa: BLE001
        stats["connect_fail"] += 1
        client_writer.close()
        return
    stats["connections"] += 1
    up, down = [0], [0]
    await asyncio.gather(
        pipe(client_reader, backend_writer, up),
        pipe(backend_reader, client_writer, down),
    )
    stats["bytes_up"] += up[0]
    stats["bytes_down"] += down[0]


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--listen", type=int, default=8022)
    parser.add_argument("--backends", required=True)
    parser.add_argument("--stats-file", default="")
    args = parser.parse_args()
    backends = [(h, int(p)) for h, p in (b.rsplit(":", 1) if ":" in b else ("127.0.0.1", b) for b in args.backends.split(","))]
    rr = itertools.cycle(backends)
    stats = {"connections": 0, "connect_fail": 0, "bytes_up": 0, "bytes_down": 0}
    server = await asyncio.start_server(lambda r, w: handle(r, w, backends, rr, stats), "127.0.0.1", args.listen, backlog=4096)
    print(f"[proxy] listening on 127.0.0.1:{args.listen} -> {backends}", flush=True)
    async with server:
        while True:
            await asyncio.sleep(5)
            if args.stats_file:
                with open(args.stats_file, "w", encoding="utf-8") as fh:
                    import json

                    fh.write(json.dumps(dict(stats, ts=time.time())))


if __name__ == "__main__":
    asyncio.run(main())
