"""Problem list (ARCHITECTURE.md §7.2, ``get_conditions``)."""

from __future__ import annotations

from enum import StrEnum

from mcp_types import ToolAnnotations
from pydantic import BaseModel, ConfigDict, Field

from scintilla.deid.obscuring import visible
from scintilla.deid.sanitize import generalise_date, safe_fhir_id
from scintilla.fhir import queries
from scintilla.fhir.access import as_dict, first_code
from scintilla.fhir.client import FhirResource
from scintilla.policy.models import DisclosureLevel, PurposeOfUse, Role, ToolPolicy
from scintilla.registry import PROVENANCE_ALLOWLIST, Provenance, ToolContext, ToolSpec
from scintilla.terminology.codes import CODED_VALUE_FIELDS, CodedValue, CodeSystem
from scintilla.tools.common import PAGE_SIZE, FhirId, identity, nested, provenance

CONDITION_SYSTEMS = frozenset({CodeSystem.ICD9CM, CodeSystem.SNOMED_CT, CodeSystem.ICD10})


class StatusFilter(StrEnum):
    ACTIVE = "active"
    RESOLVED = "resolved"
    ALL = "all"


_STATUS_PARAMS: dict[StatusFilter, list[str]] = {
    StatusFilter.ACTIVE: ["active", "recurrence", "relapse"],
    StatusFilter.RESOLVED: ["resolved", "remission", "inactive"],
    StatusFilter.ALL: [],
}


class ClinicalStatus(StrEnum):
    ACTIVE = "active"
    RECURRENCE = "recurrence"
    RELAPSE = "relapse"
    INACTIVE = "inactive"
    REMISSION = "remission"
    RESOLVED = "resolved"


class GetConditionsInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    patient_id: FhirId = Field(description="FHIR Patient logical id")
    status: StatusFilter = Field(default=StatusFilter.ACTIVE)
    limit: int = Field(default=50, ge=1, le=200)
    purpose_of_use: PurposeOfUse = Field(description="Purpose of this access; must be granted")


class ConditionItem(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str
    code: CodedValue
    clinical_status: ClinicalStatus | None
    onset: str | None = Field(description="ISO date; year-month below IDENTIFIED")
    abatement: str | None


class ConditionList(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    patient: str
    conditions: list[ConditionItem]
    provenance: Provenance


FIELD_ALLOWLIST = (
    PROVENANCE_ALLOWLIST
    | {"patient", "conditions"}
    | nested("conditions", frozenset(ConditionItem.model_fields))
    | nested("conditions.code", CODED_VALUE_FIELDS)
)


def project_condition(
    resource: FhirResource, ctx: ToolContext, level: DisclosureLevel
) -> ConditionItem | None:
    raw_id = safe_fhir_id(resource.get("id"))
    code = ctx.terminology.from_concept(resource.get("code"), CONDITION_SYSTEMS)
    if raw_id is None or code is None:
        return None
    status = first_code(resource.get("clinicalStatus"))
    return ConditionItem(
        id=identity(ctx, "condition", raw_id),
        code=code,
        clinical_status=ClinicalStatus(status)
        if isinstance(status, str) and status in ClinicalStatus._value2member_map_
        else None,
        onset=generalise_date(
            resource.get("onsetDateTime") or as_dict(resource.get("onsetPeriod")).get("start"),
            level,
        ),
        abatement=generalise_date(resource.get("abatementDateTime"), level),
    )


async def get_conditions(params: GetConditionsInput, ctx: ToolContext) -> ConditionList:
    result = await ctx.fhir.search(
        "Condition",
        queries.conditions(
            patient_id=params.patient_id,
            clinical_status=_STATUS_PARAMS[params.status],
            count=min(params.limit, PAGE_SIZE),
        ),
        max_resources=params.limit,
    )
    items = [
        c
        for c in (
            project_condition(r, ctx, ctx.disclosure_level)
            for r in visible(result.resources, ctx.obscured)
        )
        if c is not None
    ]
    return ConditionList(
        patient=identity(ctx, "patient", params.patient_id),
        conditions=items,
        provenance=provenance(ctx, count=len(items), truncated=result.truncated),
    )


SPEC = ToolSpec(
    policy=ToolPolicy(
        tool_name="get_conditions",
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
    title="Conditions",
    description=(
        "Problem list for one patient: ICD-9-CM, ICD-10 or SNOMED CT code with Italian/"
        "English label, clinical status, onset and abatement date. Filter by active, "
        "resolved or all. Does NOT return notes, narrative, free-text condition names, "
        "evidence, asserter or encounter. Requires a care relationship with the patient."
    ),
    input_model=GetConditionsInput,
    output_model=ConditionList,
    annotations=ToolAnnotations(
        title="Conditions",
        readOnlyHint=True,
        destructiveHint=False,
        idempotentHint=True,
        openWorldHint=False,
    ),
    handler=get_conditions,
    audit_fields=frozenset({"status", "limit"}),
)
