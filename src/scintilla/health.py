"""Liveness endpoint. No auth, no dependencies, no data (ARCHITECTURE.md §10.1).

``/readyz`` (FHIR, DB and Redis reachability) arrives with the Postgres slice.
"""

from __future__ import annotations

from fastmcp import FastMCP
from starlette.requests import Request
from starlette.responses import JSONResponse, Response


def register_health_routes(mcp: FastMCP) -> None:
    @mcp.custom_route("/healthz", methods=["GET"], include_in_schema=False)
    async def healthz(_: Request) -> Response:
        return JSONResponse({"status": "ok"})
