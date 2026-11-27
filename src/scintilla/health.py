"""Health endpoints. No auth, no data (ARCHITECTURE.md §10.1).

``/healthz``: liveness, no dependencies.
``/readyz``: FHIR, audit DB and Redis reachable. Names failing components only.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable

from fastmcp import FastMCP
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

Check = Callable[[], Awaitable[bool]]


async def _safe(check: Check, timeout_s: float) -> bool:
    try:
        return await asyncio.wait_for(check(), timeout=timeout_s)
    except Exception:  # noqa: BLE001 - readiness reports, never raises
        return False


def register_health_routes(
    mcp: FastMCP, checks: dict[str, Check] | None = None, *, timeout_s: float = 3.0
) -> None:
    checks = checks or {}

    @mcp.custom_route("/healthz", methods=["GET"], include_in_schema=False)
    async def healthz(_: Request) -> Response:
        return JSONResponse({"status": "ok"})

    @mcp.custom_route("/readyz", methods=["GET"], include_in_schema=False)
    async def readyz(_: Request) -> Response:
        names = sorted(checks)
        results = await asyncio.gather(*(_safe(checks[n], timeout_s) for n in names))
        failing = [n for n, ok in zip(names, results, strict=True) if not ok]
        if failing:
            return JSONResponse({"status": "not_ready", "failing": failing}, status_code=503)
        return JSONResponse({"status": "ready"})
