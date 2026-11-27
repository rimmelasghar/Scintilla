"""Approved-registry CQL measures: integrity, suppression and aggregate-only output."""

from __future__ import annotations

import base64
import hashlib
import json
from pathlib import Path
from typing import Any

import httpx
import pytest
import respx
from pydantic import ValidationError

from scintilla.cql.registry import DEFAULT_REGISTRY, MeasureRegistry
from scintilla.tools.quality import EvaluateMeasureInput, suppress
from tests.conftest import call, claims

ROOT = Path(__file__).resolve().parents[2]
SEED = ROOT / "deploy" / "docker" / "seed" / "measures"
CQL_SOURCE = (SEED / "ScintillaDiabetesHbA1cTesting.cql").read_bytes()
MEASURE_ID = "diabetes-hba1c-testing"


def quality_token(**kw: Any) -> Any:
    kw.setdefault("roles", ["idp-quality"])
    kw.setdefault("purposes", ["QUALITY"])
    kw.setdefault("scopes", ["scintilla.read", "scintilla.aggregate"])
    return claims(**kw)


def eval_args(**overrides: Any) -> dict[str, Any]:
    args = {
        "measure_id": MEASURE_ID,
        "period_start": "2025-01-01",
        "period_end": "2025-12-31",
        "purpose_of_use": "QUALITY",
    }
    args.update(overrides)
    return args


def bundle(*resources: dict[str, Any]) -> httpx.Response:
    return httpx.Response(
        200, json={"resourceType": "Bundle", "entry": [{"resource": r} for r in resources]}
    )


def library(source: bytes = CQL_SOURCE) -> dict[str, Any]:
    return {
        "resourceType": "Library",
        "id": "lib-1",
        "content": [{"contentType": "text/cql", "data": base64.b64encode(source).decode()}],
    }


def measure_report(counts: dict[str, int], score: float | None = 0.5) -> dict[str, Any]:
    group: dict[str, Any] = {
        "population": [
            {"code": {"coding": [{"code": code}]}, "count": n} for code, n in counts.items()
        ]
    }
    if score is not None:
        group["measureScore"] = {"value": score}
    return {
        "resourceType": "MeasureReport",
        "group": [group],
        "contained": [{"resourceType": "List", "entry": [{"item": {"reference": "Patient/x"}}]}],
        "evaluatedResource": [{"reference": "Patient/test-patient-001"}],
    }


def mock_engine(mock: respx.MockRouter, report: dict[str, Any], lib: dict[str, Any]) -> Any:
    mock.get("/Library").mock(side_effect=lambda r: bundle(lib))
    mock.get("/Measure").mock(
        side_effect=lambda r: bundle({"resourceType": "Measure", "id": "m-1"})
    )
    return mock.get("/Measure/m-1/$evaluate-measure").mock(
        side_effect=lambda r: httpx.Response(200, json=report)
    )


def test_registry_hash_matches_seed_library() -> None:
    measure = MeasureRegistry.load().get(MEASURE_ID)
    assert measure is not None
    assert hashlib.sha256(CQL_SOURCE).hexdigest() == measure.library_sha256
    seeded = json.loads((SEED / "Library-ScintillaDiabetesHbA1cTesting.json").read_text())
    assert base64.b64decode(seeded["content"][0]["data"]) == CQL_SOURCE


def test_registry_rejects_malformed_entries(tmp_path: Path) -> None:
    entries = json.loads(DEFAULT_REGISTRY.read_text())
    entries[0]["library_sha256"] = "not-a-hash"
    bad = tmp_path / "registry.json"
    bad.write_text(json.dumps(entries))
    with pytest.raises(ValidationError):
        MeasureRegistry.load(bad)
    with pytest.raises(ValueError, match="duplicate"):
        MeasureRegistry([*MeasureRegistry.load().all(), *MeasureRegistry.load().all()])


async def test_list_measures(app, fhir_mock: respx.MockRouter) -> None:
    mcp, _ = app
    result = await call(
        mcp, quality_token(), "list_quality_measures", {"purpose_of_use": "QUALITY"}
    )
    assert result.is_error is False
    assert [m["id"] for m in result.structured_content["measures"]] == [MEASURE_ID]
    assert len(fhir_mock.calls) == 0


async def test_evaluate_returns_aggregates_only(app, fhir_mock: respx.MockRouter) -> None:
    mcp, _ = app
    report = measure_report({"initial-population": 40, "denominator": 40, "numerator": 25}, 0.625)
    route = mock_engine(fhir_mock, report, library())

    result = await call(mcp, quality_token(), "evaluate_quality_measure", eval_args())

    assert result.is_error is False, result.content
    data = result.structured_content
    assert {p["population"]: p["count"] for p in data["populations"]} == {
        "denominator": 40,
        "initial-population": 40,
        "numerator": 25,
    }
    assert data["score"] == 0.625
    assert data["provenance"]["disclosure_level"] == "AGGREGATE_ONLY"
    assert "Patient" not in json.dumps(data)
    sent = route.calls[0].request.url.params
    assert sent["reportType"] == "population"
    assert sent["periodStart"] == "2025-01-01"


async def test_small_cells_suppressed_with_score(app, fhir_mock: respx.MockRouter) -> None:
    mcp, _ = app
    report = measure_report({"initial-population": 12, "denominator": 12, "numerator": 3}, 0.25)
    mock_engine(fhir_mock, report, library())

    data = await call(mcp, quality_token(), "evaluate_quality_measure", eval_args())
    data = data.structured_content
    numerator = next(p for p in data["populations"] if p["population"] == "numerator")
    assert numerator == {"population": "numerator", "count": None, "suppressed": True}
    assert data["score"] is None
    assert data["score_suppressed"] is True


def test_suppression_rules() -> None:
    items, score, hidden = suppress({"numerator": 0, "denominator": 10}, 0.0, 10)
    assert [i.count for i in items] == [10, 0]
    assert score == 0.0
    assert hidden is False


async def test_tampered_library_never_evaluates(app, fhir_mock: respx.MockRouter) -> None:
    mcp, _ = app
    route = mock_engine(
        fhir_mock, measure_report({"numerator": 50}), library(CQL_SOURCE + b"\n// edited")
    )
    result = await call(mcp, quality_token(), "evaluate_quality_measure", eval_args())
    assert result.is_error is True
    assert "measure_integrity" in result.content[0].text
    assert route.call_count == 0


async def test_unknown_measure_never_reaches_engine(app, fhir_mock: respx.MockRouter) -> None:
    mcp, _ = app
    result = await call(
        mcp, quality_token(), "evaluate_quality_measure", eval_args(measure_id="not-approved")
    )
    assert result.is_error is True
    assert "unknown_measure" in result.content[0].text
    assert len(fhir_mock.calls) == 0


async def test_aggregate_scope_required(app, fhir_mock: respx.MockRouter) -> None:
    mcp, _ = app
    token = quality_token(scopes=["scintilla.read"])
    result = await call(mcp, token, "evaluate_quality_measure", eval_args())
    assert result.is_error is True
    assert "missing_scope" in result.content[0].text


@pytest.mark.parametrize(
    "overrides",
    [
        {"period_start": "1999-12-31"},
        {"period_start": "2025-06-01", "period_end": "2025-01-01"},
        {"period_start": "2020-01-01", "period_end": "2024-01-02"},
        {"measure_id": "x"},
        {"measure_id": "DROP TABLE"},
        {"organization_id": "../x"},
        {"cql": "define X: true"},
    ],
)
def test_evaluate_input_bounds(overrides: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        EvaluateMeasureInput.model_validate(eval_args(**overrides))
