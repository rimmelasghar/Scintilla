"""Medications: prescriptions and medication statements (ARCHITECTURE.md §7.2).

Reads ``MedicationRequest`` (prescriptions) and ``MedicationStatement`` (what the
patient reports or was recorded as taking). The medication is taken from an
inline ``medicationCodeableConcept`` or, through ``medicationReference``, from a
contained or ``_include``d ``Medication``. Only its codes are read.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Any

from mcp_types import ToolAnnotations
from pydantic import BaseModel, ConfigDict, Field

from scintilla.deid.obscuring import Obscured, is_obscured, visible
from scintilla.deid.sanitize import generalise_date, safe_fhir_id
from scintilla.fhir import queries
from scintilla.fhir.access import as_dict, as_list
from scintilla.fhir.client import FhirResource
from scintilla.policy.models import DisclosureLevel, PurposeOfUse, Role, ToolPolicy
from scintilla.registry import PROVENANCE_ALLOWLIST, Provenance, ToolContext, ToolSpec
from scintilla.terminology.codes import CODED_VALUE_FIELDS, CodedValue, CodeSystem, Terminology
from scintilla.tools.common import PAGE_SIZE, FhirId, identity, nested, provenance

MEDICATION_SYSTEMS = frozenset(
    {CodeSystem.ATC, CodeSystem.AIC, CodeSystem.RXNORM, CodeSystem.SNOMED_CT}
)
MEDICATION_INCLUDE = frozenset({"Medication"})


class MedicationStatus(StrEnum):
    """Union of MedicationRequest and MedicationStatement status codes."""

    ACTIVE = "active"
    ON_HOLD = "on-hold"
    CANCELLED = "cancelled"
    COMPLETED = "completed"
    ENTERED_IN_ERROR = "entered-in-error"
    STOPPED = "stopped"
    DRAFT = "draft"
    INTENDED = "intended"
    NOT_TAKEN = "not-taken"
    UNKNOWN = "unknown"


class MedicationSource(StrEnum):
    PRESCRIPTION = "prescription"
    STATEMENT = "statement"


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
    source: MedicationSource
    medication: CodedValue
    status: MedicationStatus | None
    date: str | None = Field(
        description="Prescription: date authored. Statement: effective date. "
        "ISO date; year-month below IDENTIFIED"
    )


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


def _medication_code(
    resource: FhirResource,
    included: dict[str, FhirResource],
    obscured: Obscured,
    terminology: Terminology,
) -> CodedValue | None:
    inline = terminology.from_concept(resource.get("medicationCodeableConcept"), MEDICATION_SYSTEMS)
    if inline is not None:
        return inline
    ref = as_dict(resource.get("medicationReference")).get("reference")
    if not isinstance(ref, str):
        return None
    medication: dict[str, Any] | None = None
    if ref.startswith("#"):
        for contained in as_list(resource.get("contained")):
            contained = as_dict(contained)
            if contained.get("resourceType") == "Medication" and contained.get("id") == ref[1:]:
                medication = contained
                break
    else:
        medication = included.get(ref)
    if medication is None or is_obscured(medication, obscured):
        return None
    return terminology.from_concept(medication.get("code"), MEDICATION_SYSTEMS)


def project_medication(
    resource: FhirResource,
    ctx: ToolContext,
    level: DisclosureLevel,
    included: dict[str, FhirResource] | None = None,
) -> MedicationItem | None:
    raw_id = safe_fhir_id(resource.get("id"))
    medication = _medication_code(resource, included or {}, ctx.obscured, ctx.terminology)
    if raw_id is None or medication is None:
        return None
    is_statement = resource.get("resourceType") == "MedicationStatement"
    if is_statement:
        period_start = as_dict(resource.get("effectivePeriod")).get("start")
        when = resource.get("effectiveDateTime") or period_start
    else:
        when = resource.get("authoredOn")
    status = resource.get("status")
    return MedicationItem(
        id=identity(ctx, "medicationstatement" if is_statement else "medicationrequest", raw_id),
        source=MedicationSource.STATEMENT if is_statement else MedicationSource.PRESCRIPTION,
        medication=medication,
        status=MedicationStatus(status)
        if isinstance(status, str) and status in MedicationStatus._value2member_map_
        else None,
        date=generalise_date(when, level),
    )


async def get_medications(params: GetMedicationsInput, ctx: ToolContext) -> MedicationList:
    status = ["active"] if params.status is StatusFilter.ACTIVE else []
    count = min(params.limit, PAGE_SIZE)
    requests = await ctx.fhir.search(
        "MedicationRequest",
        queries.medication_requests(patient_id=params.patient_id, status=status, count=count),
        max_resources=params.limit,
        include_types=MEDICATION_INCLUDE,
    )
    statements = await ctx.fhir.search(
        "MedicationStatement",
        queries.medication_statements(patient_id=params.patient_id, status=status, count=count),
        max_resources=params.limit,
        include_types=MEDICATION_INCLUDE,
    )
    level = ctx.disclosure_level
    items: list[MedicationItem] = []
    for result in (requests, statements):
        for resource in visible(result.resources, ctx.obscured):
            item = project_medication(resource, ctx, level, result.included)
            if item is not None:
                items.append(item)
    # Newest first across both sources; undated last.
    items.sort(key=lambda m: m.date or "", reverse=True)
    truncated = requests.truncated or statements.truncated or len(items) > params.limit
    items = items[: params.limit]
    return MedicationList(
        patient=identity(ctx, "patient", params.patient_id),
        medications=items,
        provenance=provenance(ctx, count=len(items), truncated=truncated),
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
        "Medications for one patient, newest first: prescriptions (MedicationRequest) and "
        "medication statements, each with ATC, RxNorm or SNOMED CT code and Italian/"
        "English label, status and date. Does NOT return dosage instructions text, notes, "
        "prescriber, pharmacy, reasons or free-text medication names. Requires a care "
        "relationship with the patient."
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
