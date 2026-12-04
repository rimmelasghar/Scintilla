"""CQL engine adapter: HAPI FHIR clinical reasoning ``$evaluate-measure`` (ADR-0005).

Before every evaluation the engine's Library content is hashed and compared
with the registry entry, so a Library edited on the server after approval
can't run. Only population-level reports are requested; subject-level and
patient-list reports are never asked for.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import logging
import re
from dataclasses import dataclass
from datetime import date

from scintilla.cql.registry import ApprovedMeasure
from scintilla.errors import ScintillaError, UpstreamError
from scintilla.fhir.access import as_dict, as_list, first_code
from scintilla.fhir.client import FhirClient
from scintilla.policy.models import ReasonCode

logger = logging.getLogger(__name__)

_PATIENT_ID = re.compile(r"^[A-Za-z0-9\-.]{1,64}$")

POPULATION_CODES = (
    "initial-population",
    "denominator",
    "denominator-exclusion",
    "denominator-exception",
    "numerator",
    "numerator-exclusion",
)


class MeasureIntegrityError(ScintillaError):
    reason = ReasonCode.MEASURE_INTEGRITY


@dataclass(frozen=True, slots=True)
class PopulationReport:
    counts: dict[str, int]
    score: float | None


class CqlEngine:
    def __init__(self, client: FhirClient) -> None:
        self._client = client

    async def evaluate(
        self,
        measure: ApprovedMeasure,
        *,
        period_start: date,
        period_end: date,
        organization_id: str | None,
    ) -> PopulationReport:
        await self._check_library(measure)
        measure_id = await self._resolve_measure(measure)
        params = [
            ("periodStart", period_start.isoformat()),
            ("periodEnd", period_end.isoformat()),
            ("reportType", "population"),
        ]
        if organization_id is not None:
            params.append(("subject", f"Organization/{organization_id}"))
        report = await self._client.operation("Measure", measure_id, "$evaluate-measure", params)
        if report.get("resourceType") != "MeasureReport":
            raise UpstreamError()
        return _parse_report(report)

    async def evaluate_subject(
        self, measure: ApprovedMeasure, *, period_start: date, period_end: date, patient_id: str
    ) -> PopulationReport:
        """One patient's population membership. For the validation harness only:
        no MCP tool calls this, so patient-level results never reach a client."""
        await self._check_library(measure)
        measure_id = await self._resolve_measure(measure)
        if not _PATIENT_ID.fullmatch(patient_id):
            raise ValueError("invalid patient id")
        params = [
            ("periodStart", period_start.isoformat()),
            ("periodEnd", period_end.isoformat()),
            ("reportType", "subject"),
            ("subject", f"Patient/{patient_id}"),
        ]
        report = await self._client.operation("Measure", measure_id, "$evaluate-measure", params)
        if report.get("resourceType") != "MeasureReport":
            raise UpstreamError()
        return _parse_report(report)

    async def _check_library(self, measure: ApprovedMeasure) -> None:
        found = await self._client.search(
            "Library",
            [
                ("url", str(measure.library_url)),
                ("version", measure.library_version),
                ("_count", "2"),
            ],
            max_resources=2,
        )
        if len(found.resources) != 1:
            raise MeasureIntegrityError()
        for content in as_list(found.resources[0].get("content")):
            content = as_dict(content)
            if content.get("contentType") != "text/cql":
                continue
            try:
                source = base64.b64decode(str(content.get("data", "")), validate=True)
            except (binascii.Error, ValueError):
                raise MeasureIntegrityError() from None
            if hashlib.sha256(source).hexdigest() == measure.library_sha256:
                return
        logger.warning("measure library hash mismatch", extra={"measure": measure.id})
        raise MeasureIntegrityError()

    async def _resolve_measure(self, measure: ApprovedMeasure) -> str:
        found = await self._client.search(
            "Measure",
            [("url", str(measure.measure_url)), ("version", measure.version), ("_count", "2")],
            max_resources=2,
        )
        if len(found.resources) != 1:
            raise MeasureIntegrityError()
        measure_id = found.resources[0].get("id")
        if not isinstance(measure_id, str):
            raise MeasureIntegrityError()
        return measure_id


def _parse_report(report: dict[str, object]) -> PopulationReport:
    groups = as_list(report.get("group"))
    if not groups:
        raise UpstreamError()
    group = as_dict(groups[0])
    counts: dict[str, int] = {}
    for population in as_list(group.get("population")):
        population = as_dict(population)
        code = first_code(population.get("code"))
        count = population.get("count")
        if code in POPULATION_CODES and isinstance(count, int) and not isinstance(count, bool):
            if count < 0:
                raise UpstreamError()
            counts[code] = count
    score_value = as_dict(group.get("measureScore")).get("value")
    score = (
        float(score_value)
        if isinstance(score_value, int | float) and not isinstance(score_value, bool)
        else None
    )
    return PopulationReport(counts=counts, score=score)
