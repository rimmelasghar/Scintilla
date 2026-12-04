"""Oscuramento end to end: obscured data vanishes without trace (ADR-0010)."""

from __future__ import annotations

from typing import Any

import respx

from tests.conftest import PATIENT_ID, bundle_route, call, claims, lab_args, mock_allowing_fhir

ACT_REASON = "http://terminology.hl7.org/CodeSystem/v3-ActReason"
SCT = "http://snomed.info/sct"
CONF = "http://terminology.hl7.org/CodeSystem/v3-Confidentiality"
RESEARCH_REASON = {"system": ACT_REASON, "code": "HRESCH"}


def consents(*resources: dict[str, Any]) -> dict[str, Any]:
    return {"resourceType": "Bundle", "entry": [{"resource": r} for r in resources]}


def obscure_observation(ref: str) -> dict[str, Any]:
    return {
        "resourceType": "Consent",
        "id": "consent-test-osc",
        "status": "active",
        "provision": {
            "type": "permit",
            "provision": [
                {"type": "deny", "data": [{"meaning": "instance", "reference": {"reference": ref}}]}
            ],
        },
    }


async def test_obscured_observation_leaves_no_trace(app, fhir_mock: respx.MockRouter) -> None:
    mcp, _ = app
    mock_allowing_fhir(fhir_mock)
    baseline = await call(mcp, claims(), "get_lab_history", lab_args())

    fhir_mock.get("/Consent").mock(
        side_effect=bundle_route(consents(obscure_observation("Observation/obs-test-0001")))
    )
    hidden = await call(mcp, claims(), "get_lab_history", lab_args())

    assert baseline.structured_content["provenance"]["result_count"] == 2
    data = hidden.structured_content
    assert hidden.is_error is False
    assert [r["id"] for r in data["results"]] == ["obs-test-0002"]
    assert data["provenance"]["result_count"] == 1
    assert data["provenance"]["truncated"] is False
    # No field, flag or wording reveals that something was hidden.
    text = str(data).lower()
    for marker in ("obscur", "oscur", "hidden", "withheld", "consent", "obs-test-0001"):
        assert marker not in text


async def test_obscured_code_hides_condition_in_summary(app, fhir_mock: respx.MockRouter) -> None:
    mcp, _ = app
    mock_allowing_fhir(fhir_mock)
    fhir_mock.get("/Consent").mock(
        side_effect=bundle_route(
            consents(
                {
                    "resourceType": "Consent",
                    "status": "active",
                    "provision": {
                        "type": "permit",
                        "provision": [
                            {
                                "type": "deny",
                                "code": [{"coding": [{"system": SCT, "code": "44054006"}]}],
                            }
                        ],
                    },
                }
            )
        )
    )
    result = await call(
        mcp, claims(), "get_patient_summary", {"patient_id": PATIENT_ID, "purpose_of_use": "TREAT"}
    )
    codes = [c["code"]["code"] for c in result.structured_content["active_conditions"]]
    assert codes == ["401.9"]


async def test_research_opposition_does_not_block_treatment(
    app, fhir_mock: respx.MockRouter
) -> None:
    mcp, _ = app
    mock_allowing_fhir(fhir_mock)
    fhir_mock.get("/Consent").mock(
        side_effect=bundle_route(
            consents(
                {
                    "resourceType": "Consent",
                    "status": "active",
                    "provision": {
                        "type": "deny",
                        "purpose": [{"system": ACT_REASON, "code": "HRESCH"}],
                    },
                }
            )
        )
    )
    treat = await call(mcp, claims(), "get_lab_history", lab_args())
    research = await call(
        mcp,
        claims(roles=["idp-researcher"], purposes=["RESEARCH"]),
        "get_lab_history",
        lab_args(purpose_of_use="RESEARCH"),
    )
    assert treat.is_error is False
    assert research.is_error is True
    assert "consent_denied" in research.content[0].text
    assert all("/Observation" not in str(c.request.url) for c in fhir_mock.calls[-2:])


async def test_malformed_consent_denies(app, fhir_mock: respx.MockRouter) -> None:
    mcp, _ = app
    mock_allowing_fhir(fhir_mock)
    fhir_mock.get("/Consent").mock(
        side_effect=bundle_route(
            consents(
                {
                    "resourceType": "Consent",
                    "status": "active",
                    "provision": {"type": "deny", "period": {"end": "garbage"}},
                }
            )
        )
    )
    result = await call(mcp, claims(), "get_lab_history", lab_args())
    assert result.is_error is True
    assert "policy_error" in result.content[0].text
