"""Нагрузочный тест TradeSphere без внешних зависимостей.

Пример:
    python tools/load_test.py --url http://127.0.0.1:8010 \
        --paths /api/health,/api/settings,/api/plan \
        --concurrency 200 --duration 15

Для теста rate-limit можно поднять отдельный сервер с увеличенным
RATE_MAX. Публичный веб-доступ не требует авторизации.
"""

from __future__ import annotations

import argparse
import asyncio
import statistics
import time
from collections import Counter


async def _worker(client, paths, deadline, latencies, statuses):
    index = 0
    while time.perf_counter() < deadline:
        path = paths[index % len(paths)]
        index += 1
        started = time.perf_counter()
        try:
            resp = await client.get(path)
            latencies.append((time.perf_counter() - started) * 1000)
            statuses[resp.status_code] += 1
        except Exception:
            statuses["error"] += 1


async def run(args) -> None:
    import httpx

    paths = [p.strip() for p in args.paths.split(",") if p.strip()]
    latencies: list[float] = []
    statuses = Counter()
    limits = httpx.Limits(
        max_connections=args.concurrency,
        max_keepalive_connections=args.concurrency,
    )
    timeout = httpx.Timeout(20.0)
    async with httpx.AsyncClient(
        base_url=args.url,
        limits=limits,
        timeout=timeout,
    ) as client:
        # Прогрев соединений и DNS.
        await client.get("/api/health")
        deadline = time.perf_counter() + args.duration
        workers = [
            asyncio.create_task(
                _worker(client, paths, deadline, latencies, statuses)
            )
            for _ in range(args.concurrency)
        ]
        await asyncio.gather(*workers)

    total = sum(statuses.values())
    ok = statuses.get(200, 0)
    lat = sorted(latencies)
    p50 = lat[int(len(lat) * 0.50)] if lat else 0
    p95 = lat[int(len(lat) * 0.95)] if lat else 0
    p99 = lat[int(len(lat) * 0.99)] if lat else 0
    print(f"URL: {args.url}")
    print(f"Paths: {', '.join(paths)}")
    print(f"Concurrency: {args.concurrency}")
    print(f"Duration: {args.duration}s")
    print(f"Requests: {total}")
    print(f"RPS: {total / args.duration:.1f}")
    print(f"OK: {ok} ({ok / total * 100:.1f}%)" if total else "OK: 0")
    print(f"Statuses: {dict(statuses)}")
    print(f"Latency ms: p50={p50:.1f} p95={p95:.1f} p99={p99:.1f} "
          f"avg={statistics.mean(lat) if lat else 0:.1f}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:8010")
    parser.add_argument("--paths", default="/api/health")
    parser.add_argument("--concurrency", type=int, default=100)
    parser.add_argument("--duration", type=int, default=10)
    args = parser.parse_args()
    asyncio.run(run(args))


if __name__ == "__main__":
    main()
