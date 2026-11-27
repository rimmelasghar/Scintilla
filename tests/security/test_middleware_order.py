"""The middleware order is a security property (ARCHITECTURE.md §4.2)."""

from __future__ import annotations

from fastmcp.server.middleware.rate_limiting import RateLimitingMiddleware
from fastmcp.server.middleware.response_limiting import ResponseLimitingMiddleware

from scintilla.app import build_middleware
from scintilla.audit.store import InMemoryAuditStore
from scintilla.config import Settings
from scintilla.middleware.audit import AuditMiddleware
from scintilla.middleware.authorization import AuthorizationMiddleware
from scintilla.middleware.context import RequestContextMiddleware
from scintilla.middleware.errors import ErrorMaskingMiddleware
from tests.conftest import build


async def test_middleware_order(settings: Settings) -> None:
    _, deps = build(settings, InMemoryAuditStore())
    try:
        chain = [type(m) for m in build_middleware(settings, deps)]
    finally:
        await deps.fhir.aclose()
    assert chain == [
        ErrorMaskingMiddleware,
        RequestContextMiddleware,
        AuditMiddleware,  # outside rate limiting and authorization: denials are audited
        RateLimitingMiddleware,  # in-process: dev only, no redis.url
        AuthorizationMiddleware,
        ResponseLimitingMiddleware,
    ]


async def test_redis_limiter_takes_the_same_slot(settings: Settings) -> None:
    from scintilla.app import create_app
    from scintilla.middleware.rate_limit import RedisRateLimitMiddleware

    class NullRedis:
        async def eval(self, script: str, numkeys: int, *args: str) -> int:
            return 1

    _, deps = create_app(settings, audit_store=InMemoryAuditStore(), redis=NullRedis())
    try:
        chain = [type(m) for m in build_middleware(settings, deps)]
    finally:
        await deps.fhir.aclose()
    assert chain.index(RedisRateLimitMiddleware) == 3
    assert chain.index(AuditMiddleware) < chain.index(RedisRateLimitMiddleware)
    assert chain.index(RedisRateLimitMiddleware) < chain.index(AuthorizationMiddleware)


async def test_tool_refuses_to_run_without_allow_decision(settings: Settings) -> None:
    """Backstop: even called directly, a governed tool needs an allow decision."""
    import pytest

    from scintilla.errors import PolicyDenied
    from scintilla.tools.base import GovernedTool

    _, deps = build(settings, InMemoryAuditStore())
    try:
        spec = deps.specs["get_lab_history"]
        tool = GovernedTool.from_spec(
            spec, fhir=deps.fhir, pseudonymizer=deps.pseudonymizer, source="fhir"
        )
        with pytest.raises(PolicyDenied):
            await tool.run({"patient_id": "test-patient-001"})
    finally:
        await deps.fhir.aclose()
