"""HTTP surface: health endpoints carry no data; Host/Origin guard rejects rebinding."""

from __future__ import annotations

import httpx
import respx

from scintilla.config import Settings
from tests.conftest import FHIR_BASE, build


def _http_app(settings: Settings, audit_store: object) -> tuple[object, object]:
    mcp, deps = build(settings, audit_store)
    app = mcp.http_app(
        host_origin_protection=True,
        allowed_hosts=settings.host_allowlist,
        allowed_origins=settings.allowed_origins,
    )
    return app, deps


async def _get(app: object, path: str, **headers: str) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)  # type: ignore[arg-type]
    async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1:8000") as c:
        return await c.get(path, headers=headers)


async def test_healthz_and_readyz(settings: Settings, audit_store: object) -> None:
    app, deps = _http_app(settings, audit_store)
    try:
        with respx.mock(base_url=FHIR_BASE, assert_all_called=False) as mock:
            mock.get("/metadata").mock(
                return_value=httpx.Response(200, json={"resourceType": "CapabilityStatement"})
            )
            live = await _get(app, "/healthz")
            ready = await _get(app, "/readyz")
    finally:
        await deps.fhir.aclose()  # type: ignore[attr-defined]
    assert live.status_code == 200
    assert live.json() == {"status": "ok"}
    assert ready.status_code == 200
    assert ready.json() == {"status": "ready"}


async def test_readyz_names_failing_component_only(settings: Settings, audit_store: object) -> None:
    app, deps = _http_app(settings, audit_store)
    try:
        with respx.mock(base_url=FHIR_BASE, assert_all_called=False) as mock:
            mock.get("/metadata").mock(return_value=httpx.Response(500, text="stack trace here"))
            ready = await _get(app, "/readyz")
    finally:
        await deps.fhir.aclose()  # type: ignore[attr-defined]
    assert ready.status_code == 503
    assert ready.json() == {"status": "not_ready", "failing": ["fhir"]}
    assert "localhost:8080" not in ready.text


async def test_foreign_host_header_rejected(settings: Settings, audit_store: object) -> None:
    app, deps = _http_app(settings, audit_store)
    try:
        response = await _get(app, "/mcp", host="attacker.invalid")
    finally:
        await deps.fhir.aclose()  # type: ignore[attr-defined]
    assert response.status_code == 421


async def test_foreign_origin_rejected(settings: Settings, audit_store: object) -> None:
    app, deps = _http_app(settings, audit_store)
    try:
        response = await _get(app, "/mcp", origin="http://attacker.invalid")
    finally:
        await deps.fhir.aclose()  # type: ignore[attr-defined]
    assert response.status_code == 403


async def test_mcp_endpoint_requires_token(settings: Settings, audit_store: object) -> None:
    app, deps = _http_app(settings, audit_store)
    try:
        transport = httpx.ASGITransport(app=app)  # type: ignore[arg-type]
        async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1:8000") as c:
            response = await c.post(
                "/mcp",
                json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
                headers={"Accept": "application/json, text/event-stream"},
            )
    finally:
        await deps.fhir.aclose()  # type: ignore[attr-defined]
    assert response.status_code == 401
