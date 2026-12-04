"""Patient lookup and summary (ARCHITECTURE.md §7.2).

``find_patient`` is exact-match only and answers "no match" both when nobody
has the identifier and when the caller has no care relationship with the
person who does, so it can't be used to test whether someone is a patient.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated, Literal

from mcp_types import ToolAnnotations
from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, StringConstraints

from scintilla.deid.obscuring import visible
from scintilla.deid.sanitize import generalise_date, safe_fhir_id
from scintilla.fhir import queries
from scintilla.fhir.client import FhirResource
from scintilla.policy.models import DisclosureLevel, PurposeOfUse, Role, ToolPolicy
from scintilla.registry import PROVENANCE_ALLOWLIST, Provenance, ToolContext, ToolSpec
from scintilla.terminology.codes import CODED_VALUE_FIELDS, CodedValue, CodeSystem
from scintilla.tools.common import FhirId, identity, nested, provenance
from scintilla.tools.conditions import ConditionItem, project_condition
from scintilla.tools.medications import MEDICATION_INCLUDE, MedicationItem, project_medication

_CF_PATTERN = (
    r"^[A-Z]{6}[0-9LMNPQRSTUV]{2}[ABCDEHLMPRST][0-9LMNPQRSTUV]{2}"
    r"[A-Z][0-9LMNPQRSTUV]{3}[A-Z]$"
)
_SECTION_LIMIT = 20


def _upper(value: object) -> object:
    return value.strip().upper() if isinstance(value, str) else value


CodiceFiscale = Annotated[str, BeforeValidator(_upper), StringConstraints(pattern=_CF_PATTERN)]


class IdentifierType(StrEnum):
    CODICE_FISCALE = "CODICE_FISCALE"


# Identifier system URIs come from the regional profile (ADR-0012).
_PROFILE_IDENTIFIERS: dict[IdentifierType, Literal["codice_fiscale"]] = {
    IdentifierType.CODICE_FISCALE: "codice_fiscale"
}


# --- find_patient -----------------------------------------------------------


class FindPatientInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    identifier_type: IdentifierType = Field(default=IdentifierType.CODICE_FISCALE)
    identifier_value: CodiceFiscale = Field(description="Codice fiscale, exact match")
    purpose_of_use: PurposeOfUse = Field(description="Purpose of this access; must be granted")


class PatientMatch(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    matched: bool = Field(
        description="False when no patient has the identifier OR you have no care "
        "relationship with them; the two cases are deliberately indistinguishable"
    )
    patient_id: str | None
    provenance: Provenance


async def find_patient(params: FindPatientInput, ctx: ToolContext) -> PatientMatch:
    result = await ctx.fhir.search(
        "Patient",
        queries.patient_by_identifier(
            system=ctx.profile.identifier_uri(_PROFILE_IDENTIFIERS[params.identifier_type]),
            value=params.identifier_value,
        ),
        max_resources=2,
    )
    patient_id = None
    # Ambiguous matches return nothing rather than a guess.
    if len(result.resources) == 1:
        candidate = safe_fhir_id(result.resources[0].get("id"))
        if candidate is not None and await _in_care_team(ctx, candidate):
            patient_id = candidate
    return PatientMatch(
        matched=patient_id is not None,
        patient_id=patient_id,
        provenance=provenance(ctx, count=1 if patient_id else 0, truncated=False),
    )


async def _in_care_team(ctx: ToolContext, patient_id: str) -> bool:
    practitioner = ctx.principal.practitioner_id
    if practitioner is None:
        return False
    teams = await ctx.fhir.search(
        "CareTeam",
        queries.care_team_membership(patient_id=patient_id, practitioner_id=practitioner),
        max_resources=1,
    )
    return bool(teams.resources)


FIND_SPEC = ToolSpec(
    policy=ToolPolicy(
        tool_name="find_patient",
        required_scopes=frozenset({"scintilla.read"}),
        role_disclosure={Role.CLINICIAN: DisclosureLevel.IDENTIFIED},
        allowed_purposes=frozenset({PurposeOfUse.TREAT}),
        # The patient isn't known before the lookup; the handler applies the
        # care-relationship filter to the result instead.
        patient_scoped=False,
        field_allowlist=PROVENANCE_ALLOWLIST | {"matched", "patient_id"},
    ),
    title="Find patient",
    description=(
        "Exact lookup of one patient by codice fiscale. Returns only the FHIR patient id, "
        "and only when you have an active care relationship with that patient. Does NOT "
        "return names, demographics, the identifier itself, or partial/fuzzy matches; "
        "'no match' does not reveal whether the person exists."
    ),
    input_model=FindPatientInput,
    output_model=PatientMatch,
    annotations=ToolAnnotations(
        title="Find patient",
        readOnlyHint=True,
        destructiveHint=False,
        idempotentHint=True,
        openWorldHint=False,
    ),
    handler=find_patient,
    audit_fields=frozenset({"identifier_type"}),
    pseudonymized_fields=frozenset({"identifier_value"}),
)


# --- get_patient_summary ----------------------------------------------------


class Gender(StrEnum):
    MALE = "male"
    FEMALE = "female"
    OTHER = "other"
    UNKNOWN = "unknown"


class Criticality(StrEnum):
    LOW = "low"
    HIGH = "high"
    UNABLE_TO_ASSESS = "unable-to-assess"


class AllergyItem(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str
    substance: CodedValue
    criticality: Criticality | None


class PatientSummaryInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    patient_id: FhirId = Field(description="FHIR Patient logical id")
    purpose_of_use: PurposeOfUse = Field(description="Purpose of this access; must be granted")


class PatientSummary(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    patient: str
    gender: Gender | None
    birth: str | None = Field(description="Birth date at IDENTIFIED; birth year otherwise")
    deceased: bool | None
    active_conditions: list[ConditionItem]
    allergies: list[AllergyItem]
    active_medications: list[MedicationItem]
    provenance: Provenance


SUMMARY_ALLOWLIST = (
    PROVENANCE_ALLOWLIST
    | {"patient", "gender", "birth", "deceased"}
    | {"active_conditions", "allergies", "active_medications"}
    | nested("active_conditions", frozenset(ConditionItem.model_fields))
    | nested("active_conditions.code", CODED_VALUE_FIELDS)
    | nested("allergies", frozenset(AllergyItem.model_fields))
    | nested("allergies.substance", CODED_VALUE_FIELDS)
    | nested("active_medications", frozenset(MedicationItem.model_fields))
    | nested("active_medications.medication", CODED_VALUE_FIELDS)
)


def _birth(value: object, level: DisclosureLevel) -> str | None:
    generalised = generalise_date(value, DisclosureLevel.IDENTIFIED)
    if generalised is None or level is DisclosureLevel.IDENTIFIED:
        return generalised
    return generalised[:4]


def _deceased(patient: FhirResource) -> bool | None:
    flag = patient.get("deceasedBoolean")
    if isinstance(flag, bool):
        return flag
    return True if patient.get("deceasedDateTime") is not None else None


def _allergy(resource: FhirResource, ctx: ToolContext) -> AllergyItem | None:
    raw_id = safe_fhir_id(resource.get("id"))
    substance = ctx.terminology.from_concept(
        resource.get("code"), frozenset({CodeSystem.SNOMED_CT, CodeSystem.ATC, CodeSystem.RXNORM})
    )
    if raw_id is None or substance is None:
        return None
    criticality = resource.get("criticality")
    return AllergyItem(
        id=identity(ctx, "allergyintolerance", raw_id),
        substance=substance,
        criticality=Criticality(criticality)
        if isinstance(criticality, str) and criticality in Criticality._value2member_map_
        else None,
    )


async def get_patient_summary(params: PatientSummaryInput, ctx: ToolContext) -> PatientSummary:
    level = ctx.disclosure_level
    pid = params.patient_id
    patients = await ctx.fhir.search("Patient", queries.patient_by_id(patient_id=pid))
    conditions = await ctx.fhir.search(
        "Condition",
        queries.conditions(
            patient_id=pid,
            clinical_status=["active", "recurrence", "relapse"],
            count=_SECTION_LIMIT,
        ),
        max_resources=_SECTION_LIMIT,
    )
    allergies = await ctx.fhir.search(
        "AllergyIntolerance",
        queries.allergies(patient_id=pid, count=_SECTION_LIMIT),
        max_resources=_SECTION_LIMIT,
    )
    meds = await ctx.fhir.search(
        "MedicationRequest",
        queries.medication_requests(patient_id=pid, status=["active"], count=_SECTION_LIMIT),
        max_resources=_SECTION_LIMIT,
        include_types=MEDICATION_INCLUDE,
    )

    patient = patients.resources[0] if patients.resources else {}
    gender = patient.get("gender")
    cond_items = [
        c
        for c in (
            project_condition(r, ctx, level) for r in visible(conditions.resources, ctx.obscured)
        )
        if c
    ]
    allergy_items = [
        a for a in (_allergy(r, ctx) for r in visible(allergies.resources, ctx.obscured)) if a
    ]
    med_items = [
        m
        for m in (
            project_medication(r, ctx, level, meds.included)
            for r in visible(meds.resources, ctx.obscured)
        )
        if m
    ]
    return PatientSummary(
        patient=identity(ctx, "patient", pid),
        gender=Gender(gender)
        if isinstance(gender, str) and gender in Gender._value2member_map_
        else None,
        birth=_birth(patient.get("birthDate"), level),
        deceased=_deceased(patient),
        active_conditions=cond_items,
        allergies=allergy_items,
        active_medications=med_items,
        provenance=provenance(
            ctx,
            count=len(cond_items) + len(allergy_items) + len(med_items),
            truncated=conditions.truncated or allergies.truncated or meds.truncated,
        ),
    )


SUMMARY_SPEC = ToolSpec(
    policy=ToolPolicy(
        tool_name="get_patient_summary",
        required_scopes=frozenset({"scintilla.read"}),
        role_disclosure={
            Role.CLINICIAN: DisclosureLevel.IDENTIFIED,
            Role.RESEARCHER: DisclosureLevel.PSEUDONYMISED,
        },
        allowed_purposes=frozenset({PurposeOfUse.TREAT, PurposeOfUse.RESEARCH}),
        patient_scoped=True,
        patient_field="patient_id",
        field_allowlist=frozenset(SUMMARY_ALLOWLIST),
    ),
    title="Patient summary",
    description=(
        "Compact clinical summary of one patient: administrative gender, birth date (birth "
        "year below IDENTIFIED), deceased flag, up to 20 each of active conditions, active "
        "allergies and active prescriptions, all as codes with Italian/English labels. "
        "Does NOT return name, address, contacts, identifiers, notes or narrative. "
        "Requires a care relationship with the patient."
    ),
    input_model=PatientSummaryInput,
    output_model=PatientSummary,
    annotations=ToolAnnotations(
        title="Patient summary",
        readOnlyHint=True,
        destructiveHint=False,
        idempotentHint=True,
        openWorldHint=False,
    ),
    handler=get_patient_summary,
    audit_fields=frozenset(),
)
