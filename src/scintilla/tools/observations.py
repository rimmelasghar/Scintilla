"""Laboratory results by LOINC code (ARCHITECTURE.md §7.2, ``get_lab_history``)."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from enum import StrEnum
from typing import Annotated, Any, Self

from mcp_types import ToolAnnotations
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from scintilla.deid.obscuring import visible
from scintilla.deid.sanitize import (
    generalise_date,
    safe_code,
    safe_fhir_id,
    safe_number,
    safe_ucum,
)
from scintilla.fhir import queries
from scintilla.fhir.client import FhirResource
from scintilla.policy.models import DisclosureLevel, PurposeOfUse, Role, ToolPolicy
from scintilla.registry import PROVENANCE_ALLOWLIST, Provenance, ToolContext, ToolSpec
from scintilla.terminology.loinc import label_for

FhirId = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9\-.]{1,64}$")]
LoincCode = Annotated[str, StringConstraints(pattern=r"^[0-9]{1,7}-[0-9]$")]

_MIN_DATE = date(1900, 1, 1)
_UCUM_SYSTEM = "http://unitsofmeasure.org"
_PAGE_SIZE = 100


class GetLabHistoryInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    patient_id: FhirId = Field(description="FHIR Patient logical id")
    loinc_codes: list[LoincCode] = Field(
        min_length=1, max_length=10, description="LOINC codes, e.g. 4548-4 for HbA1c"
    )
    since: date = Field(description="Earliest result date (inclusive)")
    until: date | None = Field(default=None, description="Latest result date (inclusive)")
    limit: int = Field(default=50, ge=1, le=200, description="Maximum results to return")
    purpose_of_use: PurposeOfUse = Field(
        description="Purpose of this access; must be one your token grants"
    )

    @model_validator(mode="after")
    def _check_dates(self) -> Self:
        today = datetime.now(UTC).date()
        if not _MIN_DATE <= self.since <= today:
            raise ValueError("since out of range")
        if self.until is not None and not self.since <= self.until <= today + timedelta(days=1):
            raise ValueError("until out of range")
        if len(set(self.loinc_codes)) != len(self.loinc_codes):
            raise ValueError("duplicate loinc codes")
        return self


class ObservationStatus(StrEnum):
    REGISTERED = "registered"
    PRELIMINARY = "preliminary"
    FINAL = "final"
    AMENDED = "amended"
    CORRECTED = "corrected"
    CANCELLED = "cancelled"
    ENTERED_IN_ERROR = "entered-in-error"
    UNKNOWN = "unknown"


class LabResult(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str = Field(description="Observation id, or its pseudonym below IDENTIFIED")
    loinc: str
    label_it: str
    label_en: str
    value: float | None
    unit: str | None = Field(description="UCUM unit code")
    interpretation: str | None = Field(description="HL7 interpretation code, e.g. H, L, N")
    effective: str | None = Field(description="ISO date; year-month below IDENTIFIED")
    status: ObservationStatus | None


class LabHistory(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    patient: str = Field(description="Patient id, or its pseudonym below IDENTIFIED")
    results: list[LabResult]
    provenance: Provenance


FIELD_ALLOWLIST = PROVENANCE_ALLOWLIST | {
    "patient",
    "results",
    *(f"results.{name}" for name in LabResult.model_fields),
}


async def get_lab_history(params: GetLabHistoryInput, ctx: ToolContext) -> LabHistory:
    level = ctx.disclosure_level
    result = await ctx.fhir.search(
        "Observation",
        queries.observation_by_loinc(
            patient_id=params.patient_id,
            loinc_codes=list(params.loinc_codes),
            since=params.since,
            until=params.until,
            count=min(params.limit, _PAGE_SIZE),
        ),
        max_resources=params.limit,
    )
    wanted = set(params.loinc_codes)
    results = [
        r
        for r in (
            _project(resource, wanted, level, ctx)
            for resource in visible(result.resources, ctx.obscured)
        )
        if r is not None
    ]
    patient = (
        params.patient_id
        if level is DisclosureLevel.IDENTIFIED
        else ctx.pseudonymizer.pseudonym("patient", params.patient_id)
    )
    return LabHistory(
        patient=patient,
        results=results,
        provenance=Provenance(
            source=ctx.source,
            retrieved_at=datetime.now(UTC),
            disclosure_level=level,
            result_count=len(results),
            truncated=result.truncated,
        ),
    )


def _project(
    resource: FhirResource, wanted: set[str], level: DisclosureLevel, ctx: ToolContext
) -> LabResult | None:
    """Explicit allowlist projection. Narrative, notes and display text are never read."""
    raw_id = safe_fhir_id(resource.get("id"))
    loinc = _loinc_code(resource, wanted)
    if raw_id is None or loinc is None:
        return None

    quantity = _dict(resource.get("valueQuantity"))
    unit = safe_ucum(quantity.get("code")) if quantity.get("system") == _UCUM_SYSTEM else None
    if unit is None:
        unit = safe_ucum(quantity.get("unit"))

    effective = resource.get("effectiveDateTime")
    if effective is None:
        effective = _dict(resource.get("effectivePeriod")).get("start")

    raw_status = resource.get("status")
    status = (
        ObservationStatus(raw_status)
        if isinstance(raw_status, str) and raw_status in ObservationStatus._value2member_map_
        else None
    )
    label = label_for(loinc)
    return LabResult(
        id=raw_id
        if level is DisclosureLevel.IDENTIFIED
        else ctx.pseudonymizer.pseudonym("observation", raw_id),
        loinc=loinc,
        label_it=label.it,
        label_en=label.en,
        value=safe_number(quantity.get("value")),
        unit=unit,
        interpretation=_interpretation(resource),
        effective=generalise_date(effective, level),
        status=status,
    )


def _loinc_code(resource: FhirResource, wanted: set[str]) -> str | None:
    for coding in _list(_dict(resource.get("code")).get("coding")):
        coding = _dict(coding)
        code = coding.get("code")
        if (
            coding.get("system") == queries.LOINC_SYSTEM
            and isinstance(code, str)
            and code in wanted
        ):
            return code
    return None


def _interpretation(resource: FhirResource) -> str | None:
    for concept in _list(resource.get("interpretation")):
        for coding in _list(_dict(concept).get("coding")):
            code = safe_code(_dict(coding).get("code"))
            if code is not None:
                return code
    return None


def _dict(value: object) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _list(value: object) -> list[Any]:
    return value if isinstance(value, list) else []


SPEC = ToolSpec(
    policy=ToolPolicy(
        tool_name="get_lab_history",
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
    title="Lab history",
    description=(
        "Laboratory results for one patient, filtered by LOINC code and date range, "
        "newest first. Returns code, Italian/English label, numeric value, UCUM unit, "
        "interpretation code, date and status. Does NOT return narrative text, notes, "
        "free-text values, performer, specimen or any other patient's data. Requires a "
        "care relationship with the patient."
    ),
    input_model=GetLabHistoryInput,
    output_model=LabHistory,
    annotations=ToolAnnotations(
        title="Lab history",
        readOnlyHint=True,
        destructiveHint=False,
        idempotentHint=True,
        openWorldHint=False,
    ),
    handler=get_lab_history,
    audit_fields=frozenset({"loinc_codes", "since", "until", "limit"}),
)
