"""Redis-backed rate limiting, with an in-memory stand-in for the Lua bucket."""

from __future__ import annotations

from typing import Any

import respx

from scintilla.config import LimitSettings, Settings
from tests.conftest import PATIENT_ID, call, claims, lab_args, make_settings, mock_allowing_fhir


class FakeRedis:
    """Implements the limiter's script contract: a burst-sized bucket, no refill."""

    def __init__(self, fail: bool = False) -> None:
        self.fail = fail
        self.buckets: dict[str, float] = {}
        self.keys_seen: list[str] = []

    async def eval(self, script: str, numkeys: int, *keys_and_args: str) -> Any:
        if self.fail:
            raise ConnectionError("redis down")
        key, _rate, burst = keys_and_args
        self.keys_seen.append(key)
        tokens = self.buckets.get(key, float(burst))
        if tokens >= 1:
            self.buckets[key] = tokens - 1
            return 1
        self.buckets[key] = tokens
        return 0


def limited_settings() -> Settings:
    return make_settings(limits=LimitSettings(requests_per_second=0.001, burst=2))


async def _app(redis: FakeRedis, audit_store: Any) -> Any:
    from scintilla.app import create_app

    return create_app(limited_settings(), audit_store=audit_store, redis=redis)


async def test_bucket_exhaustion_denies_and_audits(
    fhir_mock: respx.MockRouter, audit_store: Any
) -> None:
    redis = FakeRedis()
    mcp, deps = await _app(redis, audit_store)
    mock_allowing_fhir(fhir_mock)
    try:
        results = [await call(mcp, claims(), "get_lab_history", lab_args()) for _ in range(3)]
    finally:
        await deps.fhir.aclose()

    assert [r.is_error for r in results] == [False, False, True]
    assert "rate_limited" in results[2].content[0].text
    assert audit_store.records[-1].entry.reason.value == "rate_limited"


async def test_buckets_are_per_subject_and_keys_hide_subject(
    fhir_mock: respx.MockRouter, audit_store: Any
) -> None:
    redis = FakeRedis()
    mcp, deps = await _app(redis, audit_store)
    mock_allowing_fhir(fhir_mock)
    try:
        for _ in range(2):
            await call(mcp, claims(sub="test-user-a"), "get_lab_history", lab_args())
        other = await call(mcp, claims(sub="test-user-b"), "get_lab_history", lab_args())
    finally:
        await deps.fhir.aclose()

    assert other.is_error is False
    assert len(set(redis.keys_seen)) == 2
    for key in redis.keys_seen:
        assert "test-user" not in key
        assert PATIENT_ID not in key


async def test_redis_failure_fails_closed(fhir_mock: respx.MockRouter, audit_store: Any) -> None:
    mcp, deps = await _app(FakeRedis(fail=True), audit_store)
    mock_allowing_fhir(fhir_mock)
    try:
        result = await call(mcp, claims(), "get_lab_history", lab_args())
    finally:
        await deps.fhir.aclose()

    assert result.is_error is True
    assert "limiter_unavailable" in result.content[0].text
    assert len(fhir_mock.calls) == 0
    assert audit_store.records[-1].entry.outcome.value == "denied"
