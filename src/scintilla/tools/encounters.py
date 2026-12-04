"""Encounter timeline (ARCHITECTURE.md §7.2, ``get_encounters``)."""

from __future__ import annotations

from datetime import date
from enum import StrEnum
from typing import Self

from mcp_types import ToolAnnotations
from pydantic import BaseModel, ConfigDict, Field, model_validator

from scintilla.deid.obscuring import visible
from scintilla.deid.sanitize import generalise_date, safe_fhir_id
from scintilla.fhir import queries
from scintilla.fhir.access import as_dict, as_list
from scintilla.fhir.client import FhirResource
from scintilla.policy.models import DisclosureLevel, PurposeOfUse, Role, ToolPolicy
from scintilla.registry import PROVENANCE_ALLOWLIST, Provenance, ToolContext, ToolSpec
from scintilla.terminology.codes import (
    CODED_VALUE_FIELDS,
    CodedValue,
    CodeSystem,
)
from scintilla.tools.common import (
    PAGE_SIZE,
    FhirId,
    check_date_range,
    identity,
    nested,
    provenance,
)


class EncounterStatus(StrEnum):
    PLANNED = "planned"
    ARRIVED = "arrived"
    TRIAGED = "triaged"
    IN_PROGRESS = "in-progress"
    ONLEAVE = "onleave"
    FINISHED = "finished"
    CANCELLED = "cancelled"
    ENTERED_IN_ERROR = "entered-in-error"
    UNKNOWN = "unknown"


class GetEncountersInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    patient_id: FhirId = Field(description="FHIR Patient logical id")
    since: date = Field(description="Earliest encounter date (inclusive)")
    until: date | None = Field(default=None, description="Latest encounter date (inclusive)")
    limit: int = Field(default=50, ge=1, le=200)
    purpose_of_use: PurposeOfUse = Field(description="Purpose of this access; must be granted")

    @model_validator(mode="after")
    def _check_dates(self) -> Self:
        check_date_range(self.since, self.until)
        return self


class EncounterItem(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str
    encounter_class: CodedValue | None
    type: CodedValue | None
    status: EncounterStatus | None
    start: str | None = Field(description="ISO date; year-month below IDENTIFIED")
    end: str | None


class EncounterList(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    patient: str
    encounters: list[EncounterItem]
    provenance: Provenance


FIELD_ALLOWLIST = (
    PROVENANCE_ALLOWLIST
    | {"patient", "encounters"}
    | nested("encounters", frozenset(EncounterItem.model_fields))
    | nested("encounters.encounter_class", CODED_VALUE_FIELDS)
    | nested("encounters.type", CODED_VALUE_FIELDS)
)


def _project(resource: FhirResource, ctx: ToolContext) -> EncounterItem | None:
    raw_id = safe_fhir_id(resource.get("id"))
    if raw_id is None:
        return None
    level = ctx.disclosure_level
    period = as_dict(resource.get("period"))
    status = resource.get("status")
    types = as_list(resource.get("type"))
    return EncounterItem(
        id=identity(ctx, "encounter", raw_id),
        encounter_class=ctx.terminology.from_coding(
            resource.get("class"), frozenset({CodeSystem.ACT_CODE})
        ),
        type=ctx.terminology.from_concept(types[0], frozenset({CodeSystem.SNOMED_CT}))
        if types
        else None,
        status=EncounterStatus(status)
        if isinstance(status, str) and status in EncounterStatus._value2member_map_
        else None,
        start=generalise_date(period.get("start"), level),
        end=generalise_date(period.get("end"), level),
    )


async def get_encounters(params: GetEncountersInput, ctx: ToolContext) -> EncounterList:
    result = await ctx.fhir.search(
        "Encounter",
        queries.encounters(
            patient_id=params.patient_id,
            since=params.since,
            until=params.until,
            count=min(params.limit, PAGE_SIZE),
        ),
        max_resources=params.limit,
    )
    items = [
        e
        for e in (_project(r, ctx) for r in visible(result.resources, ctx.obscured))
        if e is not None
    ]
    return EncounterList(
        patient=identity(ctx, "patient", params.patient_id),
        encounters=items,
        provenance=provenance(ctx, count=len(items), truncated=result.truncated),
    )


SPEC = ToolSpec(
    policy=ToolPolicy(
        tool_name="get_encounters",
        required_scopes=frozenset({"scintilla.read"}),
        role_disclosure={
            Role.CLINICIAN: DisclosureLevel.IDENTIFIED,
            Role.RESEARCHER: DisclosureLevel.PSEUDONYMISED,
        },
        allowed_purposes=frozenset({PurposeOfUse.TREAT, PurposeOfUse.RESEARCH}),
        patient_scoped=True,
        patient_field="patient_id",
        field_allowlist=frozenset(FIELD_ALLOWLIST),
    ),
    title="Encounters",
    description=(
        "Encounter timeline for one patient in a date range, newest first: class "
        "(ambulatory, emergency, inpatient...), SNOMED CT type with Italian/English "
        "label, status, start and end date. Does NOT return reasons as free text, "
        "diagnoses, participants, locations, service provider or discharge notes. "
        "Requires a care relationship with the patient."
    ),
    input_model=GetEncountersInput,
    output_model=EncounterList,
    annotations=ToolAnnotations(
        title="Encounters",
        readOnlyHint=True,
        destructiveHint=False,
        idempotentHint=True,
        openWorldHint=False,
    ),
    handler=get_encounters,
    audit_fields=frozenset({"since", "until", "limit"}),
)
