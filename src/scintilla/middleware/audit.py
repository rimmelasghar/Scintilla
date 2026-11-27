"""Audit every tool call, failing closed (AGENTS.md rules 9 and 10, ADR-0004).

Placed outside authorization so denials are audited too:
1. ATTEMPT record before rate limiting, authorization or any data access.
   If it can't be written, the call is denied.
2. OUTCOME record after the call, with the decision and status. If it can't
   be written for a successful call, the result is withheld.
Audit errors are never swallowed.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Mapping
from datetime import UTC, datetime

import mcp_types as mt
from fastmcp.server.middleware import CallNext, Middleware, MiddlewareContext
from fastmcp.tools.base import ToolResult
from pydantic import ValidationError

from scintilla.audit.store import AuditEntry, AuditOutcome, AuditPhase, AuditStore
from scintilla.context import RequestState, current_state
from scintilla.deid.pseudonymize import Pseudonymizer
from scintilla.errors import AuditUnavailable, Unauthenticated
from scintilla.middleware.errors import reason_for
from scintilla.policy.models import PurposeOfUse, ReasonCode
from scintilla.registry import PURPOSE_FIELD, ToolSpec

logger = logging.getLogger(__name__)

_DENIAL_REASONS = frozenset(
    {
        ReasonCode.UNAUTHENTICATED,
        ReasonCode.UNKNOWN_TOOL,
        ReasonCode.INVALID_INPUT,
        ReasonCode.MISSING_SCOPE,
        ReasonCode.ROLE_NOT_ALLOWED,
        ReasonCode.PURPOSE_NOT_ALLOWED,
        ReasonCode.NO_CARE_RELATIONSHIP,
        ReasonCode.CONSENT_DENIED,
        ReasonCode.POLICY_ERROR,
        ReasonCode.POLICY_DENY_ALL,
        ReasonCode.RATE_LIMITED,
        ReasonCode.LIMITER_UNAVAILABLE,
    }
)

AuditArgs = dict[str, str | int | list[str] | None]


class AuditMiddleware(Middleware):
    def __init__(
        self, store: AuditStore, specs: Mapping[str, ToolSpec], pseudonymizer: Pseudonymizer
    ) -> None:
        self._store = store
        self._specs = specs
        self._pseudonymizer = pseudonymizer

    async def on_call_tool(
        self,
        context: MiddlewareContext[mt.CallToolRequestParams],
        call_next: CallNext[mt.CallToolRequestParams, ToolResult],
    ) -> ToolResult:
        state = current_state()
        if state is None:
            raise Unauthenticated()
        tool = context.message.name
        args, patient_pseudonym, purpose = self._summarise(tool, context.message.arguments)
        base: dict[str, object] = {
            "correlation_id": state.correlation_id,
            "subject": state.principal.subject if state.principal else None,
            "client_id": state.principal.client_id if state.principal else None,
            "org": state.principal.org if state.principal else None,
            "tool": tool,
            "arguments": args,
            "patient_pseudonym": patient_pseudonym,
            "purpose": purpose,
        }

        await self._append(AuditEntry(phase=AuditPhase.ATTEMPT, timestamp=_now(), **base))

        started = time.perf_counter()
        try:
            result = await call_next(context)
        except Exception as exc:
            reason = reason_for(exc)
            outcome = AuditOutcome.DENIED if reason in _DENIAL_REASONS else AuditOutcome.ERROR
            try:
                await self._append(self._outcome(base, state, outcome, reason, started))
            except AuditUnavailable:
                # The call already failed; keep the original error for the client.
                logger.error("audit outcome write failed", extra={"tool": tool})
            raise

        # Fail closed: data the trail can't account for is not released.
        await self._append(
            self._outcome(base, state, AuditOutcome.SUCCESS, ReasonCode.ALLOWED, started)
        )
        return result

    def _outcome(
        self,
        base: dict[str, object],
        state: RequestState,
        outcome: AuditOutcome,
        reason: ReasonCode,
        started: float,
    ) -> AuditEntry:
        return AuditEntry.model_validate(
            {
                **base,
                "phase": AuditPhase.OUTCOME,
                "timestamp": _now(),
                "outcome": outcome,
                "reason": reason,
                "disclosure_level": state.decision.disclosure_level if state.decision else None,
                "resource_count": state.resource_count,
                "duration_ms": int((time.perf_counter() - started) * 1000),
            }
        )

    async def _append(self, entry: AuditEntry) -> None:
        try:
            await self._store.append(entry)
        except Exception as exc:  # noqa: BLE001 - any store failure must fail closed
            logger.error("audit write failed", extra={"error_type": type(exc).__name__})
            raise AuditUnavailable() from None

    def _summarise(
        self, tool: str, raw: Mapping[str, object] | None
    ) -> tuple[AuditArgs, str | None, PurposeOfUse | None]:
        """Pseudonymised, allowlisted argument summary. Never the raw arguments."""
        spec = self._specs.get(tool)
        if spec is None:
            return {}, None, None
        try:
            params = spec.input_model.model_validate(raw or {})
        except ValidationError:
            return {"_invalid": "true"}, None, None

        summary: AuditArgs = {}
        for name in sorted(spec.audit_fields):
            value = getattr(params, name)
            if isinstance(value, list | tuple):
                summary[name] = [str(v) for v in value]
            elif value is None or isinstance(value, int | str):
                summary[name] = value
            else:
                summary[name] = str(value)

        for name in sorted(spec.pseudonymized_fields):
            value = getattr(params, name)
            summary[name] = (
                self._pseudonymizer.pseudonym(name, str(value)) if value is not None else None
            )

        pseudonym = None
        if spec.policy.patient_field is not None:
            patient = getattr(params, spec.policy.patient_field)
            if isinstance(patient, str):
                pseudonym = self._pseudonymizer.pseudonym("patient", patient)
        purpose = getattr(params, PURPOSE_FIELD)
        return summary, pseudonym, purpose if isinstance(purpose, PurposeOfUse) else None


def _now() -> datetime:
    return datetime.now(UTC)
