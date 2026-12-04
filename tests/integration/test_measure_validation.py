"""Every packaged measure passes its validation cohort on the dev CQL engine (ADR-0013)."""

from __future__ import annotations

import pytest

from scintilla.config import FhirSettings
from scintilla.cql.client import CqlEngine
from scintilla.cql.registry import MeasureRegistry
from scintilla.cql.validate import DEFAULT_DIR, load_specs, validate_measure
from scintilla.fhir.client import FhirClient
from tests.integration.conftest import FHIR_BASE_URL

pytestmark = pytest.mark.integration

SPECS = load_specs(DEFAULT_DIR, [])


@pytest.mark.parametrize("spec", SPECS, ids=[s["measure_id"] for s in SPECS])
async def test_measure_passes_its_cohort(spec: dict) -> None:  # type: ignore[type-arg]
    client = FhirClient(FhirSettings(base_url=FHIR_BASE_URL, read_timeout_s=120))  # type: ignore[arg-type]
    try:
        result = await validate_measure(
            CqlEngine(client), MeasureRegistry.load(allow_drafts=True), spec
        )
    finally:
        await client.aclose()
    assert result.ok, result.failures
    assert result.expected_counts == result.actual_counts
