"""End to end over Streamable HTTP against the compose stack and its seed data.

Uses the dev static token from compose.dev.yml (a throwaway dev placeholder).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastmcp import Client
from fastmcp.client.transports import StreamableHttpTransport

pytestmark = pytest.mark.integration

MCP_URL = "http://127.0.0.1:8000/mcp"
DEV_TOKEN = "dev-only-static-token-0001"


async def call(tool: str, args: dict[str, Any], token: str = DEV_TOKEN) -> Any:
    transport = StreamableHttpTransport(MCP_URL, headers={"Authorization": f"Bearer {token}"})
    async with Client(transport) as client:
        return await client.call_tool(tool, args, raise_on_error=False)


def treat(**args: Any) -> dict[str, Any]:
    return {**args, "purpose_of_use": "TREAT"}


async def test_readyz_all_components() -> None:
    async with httpx.AsyncClient() as http:
        response = await http.get("http://127.0.0.1:8000/readyz")
    assert response.status_code == 200, response.text


async def test_wrong_token_rejected() -> None:
    with pytest.raises(Exception):  # noqa: B017, PT011 - transport-level 401
        await call("list_quality_measures", treat(), token="not-the-dev-token")


async def test_lab_history_for_patient_in_care() -> None:
    result = await call(
        "get_lab_history",
        treat(patient_id="dev-patient-001", loinc_codes=["4548-4"], since="2020-01-01"),
    )
    assert result.is_error is False, result.content
    values = [r["value"] for r in result.structured_content["results"]]
    assert values == [6.6, 6.9, 7.2]


async def test_patient_summary() -> None:
    result = await call("get_patient_summary", treat(patient_id="dev-patient-001"))
    assert result.is_error is False, result.content
    data = result.structured_content
    assert {c["code"]["code"] for c in data["active_conditions"]} == {"44054006", "38341003"}
    assert data["active_medications"][0]["medication"]["code"] == "A10BA02"
    assert "PazienteTest" not in str(data)


async def test_no_care_relationship_denied() -> None:
    result = await call("get_conditions", treat(patient_id="dev-patient-002"))
    assert result.is_error is True
    assert "no_care_relationship" in result.content[0].text


async def test_consent_opt_out_denied() -> None:
    result = await call("get_encounters", treat(patient_id="dev-patient-003", since="2020-01-01"))
    assert result.is_error is True
    assert "consent_denied" in result.content[0].text


SEED = Path(__file__).resolve().parents[2] / "deploy" / "docker" / "seed" / "data"


def seed_cf(patient_id: str) -> str:
    bundle = json.loads((SEED / "dev-patients.json").read_text(encoding="utf-8"))
    return str(
        next(
            e["resource"]["identifier"][0]["value"]
            for e in bundle["entry"]
            if e["resource"].get("id") == patient_id
        )
    )


async def test_find_patient_by_codice_fiscale() -> None:
    found = await call("find_patient", treat(identifier_value=seed_cf("dev-patient-001")))
    assert found.is_error is False, found.content
    assert found.structured_content["matched"] is True
    assert found.structured_content["patient_id"] == "dev-patient-001"
    hidden = await call("find_patient", treat(identifier_value=seed_cf("dev-patient-002")))
    assert hidden.structured_content["matched"] is False


async def test_quality_measure_evaluates_with_suppression() -> None:
    result = await call(
        "evaluate_quality_measure",
        {
            "measure_id": "diabetes-hba1c-testing",
            "period_start": "2025-01-01",
            "period_end": "2025-12-31",
            "purpose_of_use": "QUALITY",
        },
    )
    assert result.is_error is False, result.content
    data = result.structured_content
    assert data["provenance"]["disclosure_level"] == "AGGREGATE_ONLY"
    assert "dev-patient" not in str(data)


@pytest.mark.xfail(
    reason="Known issue: HAPI v8.0.0 clinical reasoning returns 0 for the dev measure's "
    "code-filtered retrieve although 13 seeded patients match; Scintilla's pipeline is "
    "verified by test_quality_measure_evaluates_with_suppression. Tracked for follow-up.",
    strict=False,
)
async def test_dev_measure_counts_seeded_cohort() -> None:
    result = await call(
        "evaluate_quality_measure",
        {
            "measure_id": "diabetes-hba1c-testing",
            "period_start": "2025-01-01",
            "period_end": "2025-12-31",
            "purpose_of_use": "QUALITY",
        },
    )
    counts = {p["population"]: p["count"] for p in result.structured_content["populations"]}
    assert counts["initial-population"] == 13
