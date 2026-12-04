"""Prescriptions (ARCHITECTURE.md §7.2, ``get_medications``).

v0.1 reads ``MedicationRequest`` with an inline ``medicationCodeableConcept``.
``MedicationStatement`` and referenced ``Medication`` resources come later.
"""

from __future__ import annotations

from enum import StrEnum

from mcp_types import ToolAnnotations
from pydantic import BaseModel, ConfigDict, Field

from scintilla.deid.obscuring import visible
from scintilla.deid.sanitize import generalise_date, safe_fhir_id
from scintilla.fhir import queries
from scintilla.fhir.client import FhirResource
from scintilla.policy.models import DisclosureLevel, PurposeOfUse, Role, ToolPolicy
from scintilla.registry import PROVENANCE_ALLOWLIST, Provenance, ToolContext, ToolSpec
from scintilla.terminology.codes import CODED_VALUE_FIELDS, CodedValue, CodeSystem, from_concept
from scintilla.tools.common import PAGE_SIZE, FhirId, identity, nested, provenance

MEDICATION_SYSTEMS = frozenset({CodeSystem.ATC, CodeSystem.RXNORM, CodeSystem.SNOMED_CT})


class RequestStatus(StrEnum):
    ACTIVE = "active"
    ON_HOLD = "on-hold"
    CANCELLED = "cancelled"
    COMPLETED = "completed"
    ENTERED_IN_ERROR = "entered-in-error"
    STOPPED = "stopped"
    DRAFT = "draft"
    UNKNOWN = "unknown"


class StatusFilter(StrEnum):
    ACTIVE = "active"
    ALL = "all"


class GetMedicationsInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    patient_id: FhirId = Field(description="FHIR Patient logical id")
    status: StatusFilter = Field(default=StatusFilter.ACTIVE)
    limit: int = Field(default=50, ge=1, le=200)
    purpose_of_use: PurposeOfUse = Field(description="Purpose of this access; must be granted")


class MedicationItem(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str
    medication: CodedValue
    status: RequestStatus | None
    authored: str | None = Field(description="ISO date; year-month below IDENTIFIED")


class MedicationList(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    patient: str
    medications: list[MedicationItem]
    provenance: Provenance


FIELD_ALLOWLIST = (
    PROVENANCE_ALLOWLIST
    | {"patient", "medications"}
    | nested("medications", frozenset(MedicationItem.model_fields))
    | nested("medications.medication", CODED_VALUE_FIELDS)
)


def project_medication(
    resource: FhirResource, ctx: ToolContext, level: DisclosureLevel
) -> MedicationItem | None:
    raw_id = safe_fhir_id(resource.get("id"))
    medication = from_concept(resource.get("medicationCodeableConcept"), MEDICATION_SYSTEMS)
    if raw_id is None or medication is None:
        return None
    status = resource.get("status")
    return MedicationItem(
        id=identity(ctx, "medicationrequest", raw_id),
        medication=medication,
        status=RequestStatus(status)
        if isinstance(status, str) and status in RequestStatus._value2member_map_
        else None,
        authored=generalise_date(resource.get("authoredOn"), level),
    )


async def get_medications(params: GetMedicationsInput, ctx: ToolContext) -> MedicationList:
    result = await ctx.fhir.search(
        "MedicationRequest",
        queries.medication_requests(
            patient_id=params.patient_id,
            status=["active"] if params.status is StatusFilter.ACTIVE else [],
            count=min(params.limit, PAGE_SIZE),
        ),
        max_resources=params.limit,
    )
    items = [
        m
        for m in (
            project_medication(r, ctx, ctx.disclosure_level)
            for r in visible(result.resources, ctx.obscured)
        )
        if m is not None
    ]
    return MedicationList(
        patient=identity(ctx, "patient", params.patient_id),
        medications=items,
        provenance=provenance(ctx, count=len(items), truncated=result.truncated),
    )


SPEC = ToolSpec(
    policy=ToolPolicy(
        tool_name="get_medications",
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
    title="Medications",
    description=(
        "Prescriptions (MedicationRequest) for one patient: ATC, RxNorm or SNOMED CT code "
        "with Italian/English label, status and date authored. Does NOT return dosage "
        "instructions text, notes, prescriber, pharmacy or free-text medication names. "
        "Requires a care relationship with the patient."
    ),
    input_model=GetMedicationsInput,
    output_model=MedicationList,
    annotations=ToolAnnotations(
        title="Medications",
        readOnlyHint=True,
        destructiveHint=False,
        idempotentHint=True,
        openWorldHint=False,
    ),
    handler=get_medications,
    audit_fields=frozenset({"status", "limit"}),
)
