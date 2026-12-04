"""Policy vocabulary shared by the policy engine, middleware and tool registry."""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class Role(StrEnum):
    CLINICIAN = "clinician"
    QUALITY_ANALYST = "quality_analyst"
    RESEARCHER = "researcher"
    VENDOR_APP = "vendor_app"


class PurposeOfUse(StrEnum):
    TREAT = "TREAT"
    QUALITY = "QUALITY"
    RESEARCH = "RESEARCH"


class DisclosureLevel(StrEnum):
    IDENTIFIED = "IDENTIFIED"
    PSEUDONYMISED = "PSEUDONYMISED"
    AGGREGATE_ONLY = "AGGREGATE_ONLY"


class ReasonCode(StrEnum):
    """Stable codes returned to clients and written to audit. Never carry details."""

    ALLOWED = "allowed"
    UNAUTHENTICATED = "unauthenticated"
    UNKNOWN_TOOL = "unknown_tool"
    INVALID_INPUT = "invalid_input"
    MISSING_SCOPE = "missing_scope"
    ROLE_NOT_ALLOWED = "role_not_allowed"
    PURPOSE_NOT_ALLOWED = "purpose_not_allowed"
    NO_CARE_RELATIONSHIP = "no_care_relationship"
    CONSENT_DENIED = "consent_denied"
    POLICY_ERROR = "policy_error"
    POLICY_DENY_ALL = "policy_deny_all"
    AUDIT_UNAVAILABLE = "audit_unavailable"
    RATE_LIMITED = "rate_limited"
    LIMITER_UNAVAILABLE = "limiter_unavailable"
    UPSTREAM_ERROR = "upstream_error"
    UNKNOWN_MEASURE = "unknown_measure"
    MEASURE_INTEGRITY = "measure_integrity"
    INTERNAL_ERROR = "internal_error"


class ToolPolicy(BaseModel):
    """Policy metadata every tool must declare (AGENTS.md rule 17)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    tool_name: str = Field(pattern=r"^[a-z][a-z0-9_]{2,63}$")
    required_scopes: frozenset[str] = Field(min_length=1)
    # Role -> highest disclosure level that role may receive from this tool.
    # A role absent from this map is denied.
    role_disclosure: dict[Role, DisclosureLevel] = Field(min_length=1)
    allowed_purposes: frozenset[PurposeOfUse] = Field(min_length=1)
    patient_scoped: bool
    # Name of the validated input field that holds the FHIR Patient id, if any.
    patient_field: str | None = None
    field_allowlist: frozenset[str] = Field(min_length=1)


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    allow: bool
    reason: ReasonCode
    disclosure_level: DisclosureLevel | None = None
    # Oscuramento: items the patient obscured, removed from results silently.
    obscured_refs: frozenset[str] = frozenset()
    obscured_codes: frozenset[str] = frozenset()
    obscured_labels: frozenset[str] = frozenset()

    @classmethod
    def deny(cls, reason: ReasonCode) -> Decision:
        return cls(allow=False, reason=reason)
