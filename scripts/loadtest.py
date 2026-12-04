"""Load test Scintilla over Streamable HTTP and report latency and outcomes.

    uv run python scripts/loadtest.py --concurrency 20 --duration 60

Defaults to the local dev stack and its synthetic seed patients. Point it only at
environments you operate (a staging copy with synthetic data, never production
with real patients), and pass a token for that environment in
SCINTILLA_LOADTEST_TOKEN. Expect rate limiting: the report counts it separately.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import re
import statistics
import time
from collections import Counter
from typing import Any
from urllib.parse import urlsplit

from fastmcp import Client
from fastmcp.client.transports import StreamableHttpTransport

DEFAULT_URL = "http://127.0.0.1:8000/mcp"
DEV_TOKEN = "dev-only-static-token-0001"  # noqa: S105 - dev compose placeholder, not a secret
LOCAL_HOSTS = {"127.0.0.1", "localhost"}

CALLS: list[tuple[str, dict[str, Any]]] = [
    (
        "get_lab_history",
        {
            "patient_id": "dev-patient-001",
            "loinc_codes": ["4548-4"],
            "since": "2020-01-01",
            "purpose_of_use": "TREAT",
        },
    ),
    ("get_patient_summary", {"patient_id": "dev-patient-001", "purpose_of_use": "TREAT"}),
    ("get_conditions", {"patient_id": "dev-patient-001", "purpose_of_use": "TREAT"}),
    ("get_medications", {"patient_id": "dev-patient-001", "purpose_of_use": "TREAT"}),
]
_REASON = re.compile(r"^([a-z_]+) \(correlation_id=")


async def worker(
    url: str, token: str, deadline: float, latencies: list[float], outcomes: Counter[str]
) -> None:
    transport = StreamableHttpTransport(url, headers={"Authorization": f"Bearer {token}"})
    async with Client(transport) as client:
        i = 0
        while time.monotonic() < deadline:
            tool, args = CALLS[i % len(CALLS)]
            i += 1
            start = time.perf_counter()
            try:
                result = await client.call_tool(tool, args, raise_on_error=False)
            except Exception as exc:  # noqa: BLE001 - count transport failures too
                outcomes[f"transport:{type(exc).__name__}"] += 1
                continue
            latencies.append((time.perf_counter() - start) * 1000)
            if result.is_error:
                text = result.content[0].text if result.content else ""
                match = _REASON.match(text)
                outcomes[match.group(1) if match else "error"] += 1
            else:
                outcomes["ok"] += 1


def percentile(values: list[float], pct: float) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(len(ordered) * pct))]


async def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default=DEFAULT_URL)
    parser.add_argument("--concurrency", type=int, default=10)
    parser.add_argument("--duration", type=float, default=30.0, help="seconds")
    parser.add_argument(
        "--allow-remote", action="store_true", help="target a non-local host you operate"
    )
    args = parser.parse_args()

    host = urlsplit(args.url).hostname or ""
    if host not in LOCAL_HOSTS and not args.allow_remote:
        parser.error("refusing a non-local target without --allow-remote")
    token = os.environ.get("SCINTILLA_LOADTEST_TOKEN") or (DEV_TOKEN if host in LOCAL_HOSTS else "")
    if not token:
        parser.error("set SCINTILLA_LOADTEST_TOKEN for a remote target")

    latencies: list[float] = []
    outcomes: Counter[str] = Counter()
    deadline = time.monotonic() + args.duration
    started = time.monotonic()
    await asyncio.gather(
        *(worker(args.url, token, deadline, latencies, outcomes) for _ in range(args.concurrency))
    )
    elapsed = time.monotonic() - started

    total = sum(outcomes.values())
    print(f"requests: {total} in {elapsed:.1f}s ({total / elapsed:.1f} req/s)")
    if latencies:
        print(
            f"latency ms: p50={percentile(latencies, 0.50):.1f} "
            f"p95={percentile(latencies, 0.95):.1f} p99={percentile(latencies, 0.99):.1f} "
            f"mean={statistics.fmean(latencies):.1f}"
        )
    for outcome, count in outcomes.most_common():
        print(f"  {outcome}: {count}")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
