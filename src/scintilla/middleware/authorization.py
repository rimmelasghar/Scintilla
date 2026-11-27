"""Deny-by-default authorization for every tool call (AGENTS.md rule 5)."""

from __future__ import annotations

import logging
from collections.abc import Mapping

import mcp_types as mt
from fastmcp.server.middleware import CallNext, Middleware, MiddlewareContext
from fastmcp.tools.base import ToolResult
from pydantic import ValidationError

from scintilla.context import current_state
from scintilla.errors import InvalidInput, PolicyDenied, Unauthenticated
from scintilla.policy.engine import PolicyEngine, PolicyRequest
from scintilla.policy.models import Decision, PurposeOfUse, ReasonCode
from scintilla.registry import PURPOSE_FIELD, ToolSpec

logger = logging.getLogger(__name__)


class AuthorizationMiddleware(Middleware):
    def __init__(self, policy: PolicyEngine, specs: Mapping[str, ToolSpec]) -> None:
        self._policy = policy
        self._specs = specs

    async def on_call_tool(
        self,
        context: MiddlewareContext[mt.CallToolRequestParams],
        call_next: CallNext[mt.CallToolRequestParams, ToolResult],
    ) -> ToolResult:
        state = current_state()
        if state is None or state.principal is None:
            raise Unauthenticated()

        spec = self._specs.get(context.message.name)
        if spec is None:
            state.decision = Decision.deny(ReasonCode.UNKNOWN_TOOL)
            raise PolicyDenied(ReasonCode.UNKNOWN_TOOL)

        try:
            params = spec.input_model.model_validate(context.message.arguments or {})
        except ValidationError:
            state.decision = Decision.deny(ReasonCode.INVALID_INPUT)
            raise InvalidInput() from None

        purpose = getattr(params, PURPOSE_FIELD)
        patient_field = spec.policy.patient_field
        patient_id = getattr(params, patient_field) if patient_field else None
        if not isinstance(purpose, PurposeOfUse) or (
            patient_id is not None and not isinstance(patient_id, str)
        ):
            state.decision = Decision.deny(ReasonCode.INVALID_INPUT)
            raise InvalidInput()

        decision = await self._policy.decide(
            PolicyRequest(
                principal=state.principal,
                tool=spec.policy,
                purpose=purpose,
                patient_id=patient_id,
            )
        )
        state.decision = decision
        logger.info(
            "policy decision",
            extra={
                "tool": spec.name,
                "allow": decision.allow,
                "reason": decision.reason.value,
                "correlation_id": state.correlation_id,
            },
        )
        if not decision.allow:
            raise PolicyDenied(decision.reason)
        return await call_next(context)
