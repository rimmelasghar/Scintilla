"""Per-principal rate limiting shared across replicas through Redis (ADR-0008).

Token bucket evaluated atomically in a Lua script that reads Redis's own clock,
so replicas with skewed clocks still share one bucket. Keys hold a keyed hash
of the subject, never the subject itself, and Redis stores nothing else
(ARCHITECTURE.md §9). If Redis can't answer, the call is denied: an
unavailable limiter must not become an unlimited one.
"""

from __future__ import annotations

import hashlib
import hmac
import logging
from collections.abc import Awaitable
from typing import Any, Protocol

import mcp_types as mt
from fastmcp.server.middleware import CallNext, Middleware, MiddlewareContext
from fastmcp.tools.base import ToolResult

from scintilla.context import current_state
from scintilla.errors import ScintillaError
from scintilla.policy.models import ReasonCode

logger = logging.getLogger(__name__)

TOKEN_BUCKET_LUA = """
local t = redis.call('TIME')
local now = tonumber(t[1]) + tonumber(t[2]) / 1000000
local rate = tonumber(ARGV[1])
local burst = tonumber(ARGV[2])
local data = redis.call('HMGET', KEYS[1], 'tokens', 'ts')
local tokens = tonumber(data[1]) or burst
local ts = tonumber(data[2]) or now
tokens = math.min(burst, tokens + math.max(0, now - ts) * rate)
local allowed = 0
if tokens >= 1 then
  tokens = tokens - 1
  allowed = 1
end
redis.call('HSET', KEYS[1], 'tokens', tostring(tokens), 'ts', tostring(now))
redis.call('PEXPIRE', KEYS[1], math.ceil(burst / rate * 1000) + 1000)
return allowed
"""  # noqa: S105 - Lua source, not a credential


class ScriptRunner(Protocol):
    """The slice of ``redis.asyncio.Redis`` the limiter uses."""

    def eval(self, script: str, numkeys: int, *keys_and_args: str) -> Awaitable[Any]: ...


class RedisRateLimitMiddleware(Middleware):
    def __init__(
        self,
        redis: ScriptRunner,
        *,
        rate_per_second: float,
        burst: int,
        key_secret: bytes,
        prefix: str = "scintilla:rl:",
    ) -> None:
        self._redis = redis
        self._rate = rate_per_second
        self._burst = burst
        self._key_secret = key_secret
        self._prefix = prefix

    def _key(self) -> str:
        state = current_state()
        subject = (
            state.principal.subject if state is not None and state.principal is not None else ""
        )
        digest = hmac.new(self._key_secret, subject.encode(), hashlib.sha256).hexdigest()[:32]
        return f"{self._prefix}{digest}"

    async def on_call_tool(
        self,
        context: MiddlewareContext[mt.CallToolRequestParams],
        call_next: CallNext[mt.CallToolRequestParams, ToolResult],
    ) -> ToolResult:
        try:
            allowed = await self._redis.eval(
                TOKEN_BUCKET_LUA, 1, self._key(), str(self._rate), str(self._burst)
            )
        except Exception as exc:  # noqa: BLE001 - limiter failure must fail closed
            logger.warning("rate limiter unavailable", extra={"error_type": type(exc).__name__})
            raise ScintillaError(ReasonCode.LIMITER_UNAVAILABLE) from None
        if int(allowed) != 1:
            raise ScintillaError(ReasonCode.RATE_LIMITED)
        return await call_next(context)
