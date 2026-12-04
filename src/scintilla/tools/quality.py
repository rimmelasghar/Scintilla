"""Quality indicators from approved CQL measures (ARCHITECTURE.md §7.2-7.3).

Aggregate only: counts and a score, never patient lists. Counts below the
small-cell threshold are suppressed, and so is any score derived from them.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Self

from mcp_types import ToolAnnotations
from pydantic import BaseModel, ConfigDict, Field, model_validator

from scintilla.cql.registry import ApprovedMeasure
from scintilla.errors import ScintillaError
from scintilla.policy.models import DisclosureLevel, PurposeOfUse, ReasonCode, Role, ToolPolicy
from scintilla.registry import PROVENANCE_ALLOWLIST, Provenance, ToolContext, ToolSpec
from scintilla.tools.common import FhirId, nested, provenance

_EARLIEST = date(2000, 1, 1)
_MAX_PERIOD_DAYS = 3 * 366

_AGGREGATE_ROLES = {
    Role.QUALITY_ANALYST: DisclosureLevel.AGGREGATE_ONLY,
    Role.RESEARCHER: DisclosureLevel.AGGREGATE_ONLY,
    Role.CLINICIAN: DisclosureLevel.AGGREGATE_ONLY,
}
_AGGREGATE_PURPOSES = frozenset({PurposeOfUse.QUALITY, PurposeOfUse.RESEARCH, PurposeOfUse.TREAT})

_ANNOTATIONS = {
    "readOnlyHint": True,
    "destructiveHint": False,
    "idempotentHint": True,
    "openWorldHint": False,
}


# --- list_quality_measures --------------------------------------------------


class ListMeasuresInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    purpose_of_use: PurposeOfUse = Field(description="Purpose of this access; must be granted")


class MeasureInfo(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str
    version: str
    status: str = Field(description="validated, or draft (dev only, not for clinical use)")
    title_it: str
    title_en: str
    description: str


class MeasureCatalog(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    measures: list[MeasureInfo]
    provenance: Provenance


async def list_quality_measures(params: ListMeasuresInput, ctx: ToolContext) -> MeasureCatalog:
    items = [
        MeasureInfo(
            id=m.id,
            version=m.version,
            status=m.status.value,
            title_it=m.title_it,
            title_en=m.title_en,
            description=m.description,
        )
        for m in ctx.measures.all()
    ]
    return MeasureCatalog(
        measures=items, provenance=provenance(ctx, count=len(items), truncated=False)
    )


LIST_SPEC = ToolSpec(
    policy=ToolPolicy(
        tool_name="list_quality_measures",
        required_scopes=frozenset({"scintilla.aggregate"}),
        role_disclosure=_AGGREGATE_ROLES,
        allowed_purposes=_AGGREGATE_PURPOSES,
        patient_scoped=False,
        field_allowlist=PROVENANCE_ALLOWLIST
        | {"measures"}
        | nested("measures", frozenset(MeasureInfo.model_fields)),
    ),
    title="Quality measures",
    description=(
        "Lists the quality measures approved to run on this server (id, version, Italian/"
        "English title, description). Does NOT return CQL source, measure logic, or any "
        "patient data. Use evaluate_quality_measure to compute one."
    ),
    input_model=ListMeasuresInput,
    output_model=MeasureCatalog,
    annotations=ToolAnnotations(title="Quality measures", **_ANNOTATIONS),
    handler=list_quality_measures,
    audit_fields=frozenset(),
)


# --- evaluate_quality_measure -----------------------------------------------


class EvaluateMeasureInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    measure_id: str = Field(
        pattern=r"^[a-z][a-z0-9\-]{2,63}$", description="Id from list_quality_measures"
    )
    period_start: date
    period_end: date
    organization_id: FhirId | None = Field(
        default=None, description="Restrict to one FHIR Organization (if the engine supports it)"
    )
    purpose_of_use: PurposeOfUse = Field(description="Purpose of this access; must be granted")

    @model_validator(mode="after")
    def _check_period(self) -> Self:
        today = datetime.now(UTC).date()
        if not _EARLIEST <= self.period_start <= self.period_end <= today:
            raise ValueError("period out of range")
        if (self.period_end - self.period_start).days > _MAX_PERIOD_DAYS:
            raise ValueError("period longer than 3 years")
        return self


class PopulationCount(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    population: str = Field(description="FHIR measure-population code, e.g. numerator")
    count: int | None = Field(description="Null when suppressed")
    suppressed: bool


class MeasureResult(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    measure_id: str
    measure_version: str
    period_start: date
    period_end: date
    populations: list[PopulationCount]
    score: float | None = Field(description="Proportion; null when suppressed or unavailable")
    score_suppressed: bool
    small_cell_threshold: int
    provenance: Provenance


def suppress(
    counts: dict[str, int], score: float | None, k: int
) -> tuple[list[PopulationCount], float | None, bool]:
    """Small-cell suppression: 0 < count < k is hidden (ARCHITECTURE.md §6.4).

    Zero is shown: it discloses nothing about any individual. A score is hidden
    whenever any population feeding it is hidden.
    """
    items: list[PopulationCount] = []
    any_hidden = False
    for code in sorted(counts):
        n = counts[code]
        hidden = 0 < n < k
        any_hidden = any_hidden or hidden
        items.append(
            PopulationCount(population=code, count=None if hidden else n, suppressed=hidden)
        )
    return items, (None if any_hidden else score), any_hidden


async def evaluate_quality_measure(params: EvaluateMeasureInput, ctx: ToolContext) -> MeasureResult:
    measure: ApprovedMeasure | None = ctx.measures.get(params.measure_id)
    if measure is None:
        # Checked before any engine call: unknown ids never reach the CQL engine.
        raise ScintillaError(ReasonCode.UNKNOWN_MEASURE)
    report = await ctx.cql.evaluate(
        measure,
        period_start=params.period_start,
        period_end=params.period_end,
        organization_id=params.organization_id,
    )
    k = ctx.small_cell_threshold
    populations, score, score_hidden = suppress(report.counts, report.score, k)
    return MeasureResult(
        measure_id=measure.id,
        measure_version=measure.version,
        period_start=params.period_start,
        period_end=params.period_end,
        populations=populations,
        score=score,
        score_suppressed=score_hidden,
        small_cell_threshold=k,
        provenance=provenance(ctx, count=len(populations), truncated=False),
    )


EVALUATE_SPEC = ToolSpec(
    policy=ToolPolicy(
        tool_name="evaluate_quality_measure",
        required_scopes=frozenset({"scintilla.aggregate"}),
        role_disclosure=_AGGREGATE_ROLES,
        allowed_purposes=_AGGREGATE_PURPOSES,
        patient_scoped=False,
        field_allowlist=PROVENANCE_ALLOWLIST
        | {
            "measure_id",
            "measure_version",
            "period_start",
            "period_end",
            "populations",
            "score",
            "score_suppressed",
            "small_cell_threshold",
        }
        | nested("populations", frozenset(PopulationCount.model_fields)),
    ),
    title="Evaluate quality measure",
    description=(
        "Computes one approved quality measure for a period (max 3 years) with the CQL "
        "engine and returns population counts and the score. Counts between 1 and the "
        "small-cell threshold are suppressed. Does NOT return patient lists, patient ids, "
        "subject-level reports or CQL source, and cannot run arbitrary CQL."
    ),
    input_model=EvaluateMeasureInput,
    output_model=MeasureResult,
    annotations=ToolAnnotations(title="Evaluate quality measure", **_ANNOTATIONS),
    handler=evaluate_quality_measure,
    audit_fields=frozenset({"measure_id", "period_start", "period_end", "organization_id"}),
)
