"""Outermost middleware: opaque errors for clients, PHI-free logs.

FastMCP's built-in ErrorHandlingMiddleware copies ``str(error)`` into both the
client message and the log line. A Pydantic error would then echo tool
arguments, so Scintilla uses this replacement (AGENTS.md rule 3, §4 Errors).
"""

from __future__ import annotations

import logging
import uuid
from typing import Any

import mcp_types as mt
from fastmcp.exceptions import ToolError
from fastmcp.server.middleware import CallNext, Middleware, MiddlewareContext
from fastmcp.server.middleware.rate_limiting import RateLimitError
from fastmcp.tools.base import ToolResult

from scintilla.context import RequestState, reset_state, set_state
from scintilla.errors import ScintillaError
from scintilla.policy.models import ReasonCode

logger = logging.getLogger("scintilla.errors")


def reason_for(exc: BaseException) -> ReasonCode:
    seen: set[int] = set()
    current: BaseException | None = exc
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        if isinstance(current, ScintillaError):
            return current.reason
        if isinstance(current, RateLimitError):
            return ReasonCode.RATE_LIMITED
        current = current.__cause__ or current.__context__
    return ReasonCode.INTERNAL_ERROR


class ErrorMaskingMiddleware(Middleware):
    async def on_call_tool(
        self,
        context: MiddlewareContext[mt.CallToolRequestParams],
        call_next: CallNext[mt.CallToolRequestParams, ToolResult],
    ) -> ToolResult:
        # The correlation id is created here, outermost, so it is still known when
        # an error reaches this handler; inner middleware reuses this state.
        state = RequestState(correlation_id=uuid.uuid4().hex, tool_name=context.message.name)
        handle = set_state(state)
        try:
            return await call_next(context)
        except Exception as exc:  # noqa: BLE001 - every error is masked here
            reason = reason_for(exc)
            correlation_id = state.correlation_id
            log: dict[str, Any] = {
                "tool": context.message.name,
                "reason": reason.value,
                "correlation_id": correlation_id,
                "error_type": type(exc).__name__,
            }
            logger.info("tool call failed", extra=log)
            raise ToolError(f"{reason.value} (correlation_id={correlation_id})") from None
        finally:
            reset_state(handle)
