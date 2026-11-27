"""The Lua token bucket against the compose Redis."""

from __future__ import annotations

import uuid

import pytest
from redis.asyncio import Redis

from scintilla.middleware.rate_limit import TOKEN_BUCKET_LUA
from tests.integration.conftest import REDIS_URL

pytestmark = pytest.mark.integration


async def test_bucket_allows_burst_then_denies() -> None:
    redis = Redis.from_url(REDIS_URL)
    key = f"scintilla:rl:it-{uuid.uuid4().hex}"
    try:
        results = [int(await redis.eval(TOKEN_BUCKET_LUA, 1, key, "0.001", "3")) for _ in range(5)]
        ttl = await redis.pttl(key)
    finally:
        await redis.delete(key)
        await redis.aclose()
    assert results == [1, 1, 1, 0, 0]
    assert ttl > 0
