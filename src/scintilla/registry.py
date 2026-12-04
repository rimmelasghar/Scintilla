"""Tool specifications: the declarative contract every tool must satisfy.

Lives outside ``tools/`` so middleware can read tool policy metadata without
importing from ``tools`` (layering rule, ARCHITECTURE.md §4.1).
Construction fails when any required declaration is missing (AGENTS.md rule 17).
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from mcp_types import ToolAnnotations
from pydantic import BaseModel, ConfigDict, Field

from scintilla.auth.principal import Principal
from scintilla.cql.client import CqlEngine
from scintilla.cql.registry import MeasureRegistry
from scintilla.deid.obscuring import NOTHING, Obscured
from scintilla.deid.projection import check_allowlist
from scintilla.deid.pseudonymize import Pseudonymizer
from scintilla.fhir.client import FhirClient
from scintilla.policy.models import DisclosureLevel, PurposeOfUse, ToolPolicy
from scintilla.profiles import RegionalProfile
from scintilla.terminology.codes import Terminology

PURPOSE_FIELD = "purpose_of_use"
PROVENANCE_FIELD = "provenance"

PROVENANCE_ALLOWLIST = frozenset(
    {
        "provenance",
        "provenance.source",
        "provenance.retrieved_at",
        "provenance.disclosure_level",
        "provenance.result_count",
        "provenance.truncated",
    }
)


class Provenance(BaseModel):
    """Attached to every tool result (ARCHITECTURE.md §7.1 principle 4)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    source: str = Field(description="Logical name of the FHIR source, not its URL")
    retrieved_at: datetime
    disclosure_level: DisclosureLevel
    result_count: int = Field(ge=0)
    truncated: bool


@dataclass(frozen=True, slots=True)
class ToolRuntime:
    """Collaborators shared by every tool call, wired once by create_app."""

    fhir: FhirClient
    pseudonymizer: Pseudonymizer
    source: str
    measures: MeasureRegistry
    cql: CqlEngine
    small_cell_threshold: int
    profile: RegionalProfile
    terminology: Terminology


@dataclass(frozen=True, slots=True)
class ToolContext:
    """What a handler may use. Deliberately excludes policy and audit."""

    fhir: FhirClient
    pseudonymizer: Pseudonymizer
    disclosure_level: DisclosureLevel
    principal: Principal
    source: str
    measures: MeasureRegistry
    cql: CqlEngine
    small_cell_threshold: int
    profile: RegionalProfile
    terminology: Terminology
    # Oscuramento from the policy decision; tools drop these before projecting.
    obscured: Obscured = NOTHING


# Handlers take their own input model and return their own output model; the
# precise types vary per tool, so the shared signature uses Any for the input.
Handler = Callable[[Any, ToolContext], Awaitable[BaseModel]]


@dataclass(frozen=True, slots=True)
class ToolSpec:
    policy: ToolPolicy
    title: str
    description: str
    input_model: type[BaseModel]
    output_model: type[BaseModel]
    annotations: ToolAnnotations
    handler: Handler
    # Input fields that are safe to copy into audit records verbatim
    # (codes, dates, limits). The patient field is never listed here; audit
    # stores its pseudonym instead.
    audit_fields: frozenset[str]
    # Input fields holding identifiers that audit stores only as pseudonyms
    # (e.g. a codice fiscale used for lookup). Never copied in clear.
    pseudonymized_fields: frozenset[str] = frozenset()

    def __post_init__(self) -> None:
        name = self.policy.tool_name
        for model, kind in ((self.input_model, "input"), (self.output_model, "output")):
            if model.model_config.get("extra") != "forbid":
                raise ValueError(f"{name}: {kind} model must set extra='forbid'")
        if self.input_model.model_config.get("frozen") is not True:
            raise ValueError(f"{name}: input model must be frozen")

        fields = self.input_model.model_fields
        if PURPOSE_FIELD not in fields or fields[PURPOSE_FIELD].annotation is not PurposeOfUse:
            raise ValueError(f"{name}: input model must declare {PURPOSE_FIELD}: PurposeOfUse")
        if self.policy.patient_scoped and (
            self.policy.patient_field is None or self.policy.patient_field not in fields
        ):
            raise ValueError(f"{name}: patient-scoped tool must name its patient_field")
        if self.policy.patient_field is not None and self.policy.patient_field in self.audit_fields:
            raise ValueError(f"{name}: patient_field must not be an audit field")
        if not self.audit_fields <= set(fields):
            raise ValueError(f"{name}: audit_fields must be input fields")
        if not self.pseudonymized_fields <= set(fields):
            raise ValueError(f"{name}: pseudonymized_fields must be input fields")
        if self.pseudonymized_fields & self.audit_fields:
            raise ValueError(f"{name}: a pseudonymized field must not be an audit field")

        out_fields = self.output_model.model_fields
        if (
            PROVENANCE_FIELD not in out_fields
            or out_fields[PROVENANCE_FIELD].annotation is not Provenance
        ):
            raise ValueError(f"{name}: output model must declare provenance: Provenance")

        ann = self.annotations
        if ann.read_only_hint is not True:
            # v0.x is read-only (ADR-0003, AGENTS.md rule 15).
            raise ValueError(f"{name}: readOnlyHint must be True")
        if ann.idempotent_hint is None or ann.open_world_hint is None:
            raise ValueError(f"{name}: idempotentHint and openWorldHint must be declared")
        if ann.destructive_hint:
            raise ValueError(f"{name}: destructive tools are not allowed")
        if len(self.description) < 40:
            raise ValueError(f"{name}: description must state what the tool does not return")

        check_allowlist(self.output_model, self.policy.field_allowlist)

    @property
    def name(self) -> str:
        return self.policy.tool_name
