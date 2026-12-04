"""Deny-by-default policy engine (ARCHITECTURE.md §6.3).

A call is allowed only when every check passes. Cheap, local checks run first,
so a call that fails on role, scope or purpose never causes an outbound request.
Any error inside a check is a deny, never an allow.
"""

from __future__ import annotations

import logging
from typing import Protocol

from pydantic import BaseModel, ConfigDict

from scintilla.auth.principal import Principal
from scintilla.policy.consent import ConsentResult
from scintilla.policy.models import (
    Decision,
    DisclosureLevel,
    PurposeOfUse,
    ReasonCode,
    Role,
    ToolPolicy,
)

logger = logging.getLogger(__name__)

_LEVEL_RANK = {
    DisclosureLevel.AGGREGATE_ONLY: 0,
    DisclosureLevel.PSEUDONYMISED: 1,
    DisclosureLevel.IDENTIFIED: 2,
}

# Which purposes each role may act under. v0.1 keeps this in code; moving it to
# YAML/DB configuration is tracked in ARCHITECTURE.md §6.3.
DEFAULT_ROLE_PURPOSES: dict[Role, frozenset[PurposeOfUse]] = {
    Role.CLINICIAN: frozenset({PurposeOfUse.TREAT}),
    Role.QUALITY_ANALYST: frozenset({PurposeOfUse.QUALITY}),
    Role.RESEARCHER: frozenset({PurposeOfUse.RESEARCH}),
    Role.VENDOR_APP: frozenset(),
}

# Highest disclosure level a purpose can ever justify.
DEFAULT_PURPOSE_CAP: dict[PurposeOfUse, DisclosureLevel] = {
    PurposeOfUse.TREAT: DisclosureLevel.IDENTIFIED,
    PurposeOfUse.QUALITY: DisclosureLevel.PSEUDONYMISED,
    PurposeOfUse.RESEARCH: DisclosureLevel.PSEUDONYMISED,
}


class PolicyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    principal: Principal
    tool: ToolPolicy
    purpose: PurposeOfUse
    patient_id: str | None


class PolicyEngine(Protocol):
    async def decide(self, request: PolicyRequest) -> Decision: ...


class CareRelationshipChecker(Protocol):
    async def has_relationship(self, principal: Principal, patient_id: str) -> bool: ...


class ConsentChecker(Protocol):
    async def evaluate(self, patient_id: str, purpose: PurposeOfUse) -> ConsentResult: ...


class DenyAllPolicy:
    """Denies everything. Used by the security suite and as a safe fallback."""

    async def decide(self, request: PolicyRequest) -> Decision:
        return Decision.deny(ReasonCode.POLICY_DENY_ALL)


class RuleBasedPolicy:
    def __init__(
        self,
        *,
        care: CareRelationshipChecker,
        consent: ConsentChecker,
        role_purposes: dict[Role, frozenset[PurposeOfUse]] | None = None,
        purpose_cap: dict[PurposeOfUse, DisclosureLevel] | None = None,
    ) -> None:
        self._care = care
        self._consent = consent
        self._role_purposes = role_purposes or DEFAULT_ROLE_PURPOSES
        self._purpose_cap = purpose_cap or DEFAULT_PURPOSE_CAP

    async def decide(self, request: PolicyRequest) -> Decision:
        try:
            return await self._decide(request)
        except Exception as exc:  # noqa: BLE001 - any failure must become a deny
            logger.warning("policy check failed", extra={"error_type": type(exc).__name__})
            return Decision.deny(ReasonCode.POLICY_ERROR)

    async def _decide(self, req: PolicyRequest) -> Decision:
        principal, tool = req.principal, req.tool

        if not tool.required_scopes <= principal.scopes:
            return Decision.deny(ReasonCode.MISSING_SCOPE)

        if req.purpose not in tool.allowed_purposes or req.purpose not in principal.purposes:
            return Decision.deny(ReasonCode.PURPOSE_NOT_ALLOWED)

        level = self._best_level(principal.roles, tool, req.purpose)
        if level is None:
            return Decision.deny(ReasonCode.ROLE_NOT_ALLOWED)

        if tool.patient_scoped:
            if req.patient_id is None or level is DisclosureLevel.AGGREGATE_ONLY:
                return Decision.deny(ReasonCode.ROLE_NOT_ALLOWED)
            # v0.1 requires a care relationship for every patient-scoped call,
            # whatever the purpose. Research access without one needs an ADR.
            if not await self._care.has_relationship(principal, req.patient_id):
                return Decision.deny(ReasonCode.NO_CARE_RELATIONSHIP)
            consent = await self._consent.evaluate(req.patient_id, req.purpose)
            if not consent.permitted:
                return Decision.deny(ReasonCode.CONSENT_DENIED)
            return Decision(
                allow=True,
                reason=ReasonCode.ALLOWED,
                disclosure_level=level,
                obscured_refs=consent.obscured_refs,
                obscured_codes=consent.obscured_codes,
                obscured_labels=consent.obscured_labels,
            )

        return Decision(allow=True, reason=ReasonCode.ALLOWED, disclosure_level=level)

    def _best_level(
        self, roles: frozenset[Role], tool: ToolPolicy, purpose: PurposeOfUse
    ) -> DisclosureLevel | None:
        cap = self._purpose_cap.get(purpose)
        if cap is None:
            return None
        best: DisclosureLevel | None = None
        for role in roles:
            if purpose not in self._role_purposes.get(role, frozenset()):
                continue
            tool_level = tool.role_disclosure.get(role)
            if tool_level is None:
                continue
            level = min(tool_level, cap, key=_LEVEL_RANK.__getitem__)
            if best is None or _LEVEL_RANK[level] > _LEVEL_RANK[best]:
                best = level
        return best
