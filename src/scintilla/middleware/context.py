"""Correlation ID and the verified Principal for the current tool call."""

from __future__ import annotations

import uuid
from collections.abc import Callable

import mcp_types as mt
from fastmcp.server.auth.auth import AccessToken
from fastmcp.server.dependencies import get_access_token
from fastmcp.server.middleware import CallNext, Middleware, MiddlewareContext
from fastmcp.tools.base import ToolResult

from scintilla.auth.principal import principal_from_claims
from scintilla.config import AuthSettings
from scintilla.context import RequestState, current_state, reset_state, set_state


class RequestContextMiddleware(Middleware):
    def __init__(
        self,
        auth: AuthSettings,
        token_source: Callable[[], AccessToken | None] = get_access_token,
    ) -> None:
        self._auth = auth
        self._token_source = token_source

    async def on_call_tool(
        self,
        context: MiddlewareContext[mt.CallToolRequestParams],
        call_next: CallNext[mt.CallToolRequestParams, ToolResult],
    ) -> ToolResult:
        # Reuse the state the error middleware opened (same correlation id); open one
        # if this middleware runs alone, e.g. in a focused test.
        existing = current_state()
        state = existing or RequestState(
            correlation_id=uuid.uuid4().hex, tool_name=context.message.name
        )
        state.principal = None
        token = self._token_source()
        if token is not None:
            # Claims come from a token FastMCP has already verified.
            state.principal = principal_from_claims(
                client_id=token.client_id,
                scopes=list(token.scopes),
                claims=token.claims,
                auth=self._auth,
            )
        if existing is not None:
            return await call_next(context)
        handle = set_state(state)
        try:
            return await call_next(context)
        finally:
            reset_state(handle)
