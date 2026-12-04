"""Output projection and validation for the patient, condition, medication and encounter tools."""

from __future__ import annotations

from typing import Any

import httpx
import pytest
import respx
from pydantic import ValidationError

from scintilla.tools.encounters import GetEncountersInput
from scintilla.tools.patient import FindPatientInput
from tests.conftest import CODICE_FISCALE, PATIENT_ID, call, claims, mock_allowing_fhir


async def test_patient_summary_identified(app, fhir_mock: respx.MockRouter) -> None:
    mcp, _ = app
    mock_allowing_fhir(fhir_mock)
    result = await call(
        mcp, claims(), "get_patient_summary", {"patient_id": PATIENT_ID, "purpose_of_use": "TREAT"}
    )
    data = result.structured_content
    assert data["patient"] == PATIENT_ID
    assert data["gender"] == "male"
    assert data["birth"] == "1980-01-01"
    assert data["deceased"] is False
    assert [c["code"]["code"] for c in data["active_conditions"]] == ["44054006", "401.9"]
    assert data["active_conditions"][0]["code"]["label_it"] == "Diabete mellito di tipo 2"
    assert data["allergies"][0]["criticality"] == "high"
    # Inline code, then the request whose Medication arrives through _include.
    assert [m["medication"]["code"] for m in data["active_medications"]] == ["A10BA02", "C10AA05"]
    assert set(data) == {
        "patient",
        "gender",
        "birth",
        "deceased",
        "active_conditions",
        "allergies",
        "active_medications",
        "provenance",
    }


async def test_patient_summary_research_generalises_birth(app, fhir_mock: respx.MockRouter) -> None:
    mcp, _ = app
    mock_allowing_fhir(fhir_mock)
    token = claims(roles=["idp-researcher"], purposes=["RESEARCH"])
    result = await call(
        mcp, token, "get_patient_summary", {"patient_id": PATIENT_ID, "purpose_of_use": "RESEARCH"}
    )
    data = result.structured_content
    assert data["birth"] == "1980"
    assert data["active_conditions"][0]["onset"] == "2019-06"


async def test_conditions_drop_uncoded_entries(app, fhir_mock: respx.MockRouter) -> None:
    mcp, _ = app
    mock_allowing_fhir(fhir_mock)
    result = await call(
        mcp, claims(), "get_conditions", {"patient_id": PATIENT_ID, "purpose_of_use": "TREAT"}
    )
    ids = [c["id"] for c in result.structured_content["conditions"]]
    assert ids == ["cond-test-0001", "cond-test-0002"]
    assert result.structured_content["conditions"][1]["code"]["system"] == "ICD9CM"


async def test_encounters_projection(app, fhir_mock: respx.MockRouter) -> None:
    mcp, _ = app
    mock_allowing_fhir(fhir_mock)
    result = await call(
        mcp,
        claims(),
        "get_encounters",
        {"patient_id": PATIENT_ID, "since": "2020-01-01", "purpose_of_use": "TREAT"},
    )
    enc = result.structured_content["encounters"][0]
    assert enc["encounter_class"]["code"] == "AMB"
    assert enc["type"]["label_en"] == "Encounter for check up"
    assert enc["start"] == "2025-09-01"


async def test_find_patient_with_care_relationship(app, fhir_mock: respx.MockRouter) -> None:
    mcp, _ = app
    mock_allowing_fhir(fhir_mock)
    result = await call(
        mcp,
        claims(),
        "find_patient",
        {"identifier_value": CODICE_FISCALE.lower(), "purpose_of_use": "TREAT"},
    )
    assert result.structured_content["matched"] is True
    assert result.structured_content["patient_id"] == PATIENT_ID
    sent = [str(c.request.url) for c in fhir_mock.calls if "/Patient" in str(c.request.url)]
    assert sent
    assert "codiceFiscale" in sent[0]


@pytest.mark.parametrize("case", ["no_care_team", "not_found", "ambiguous", "no_practitioner"])
async def test_find_patient_no_match_is_uniform(
    app, fhir_mock: respx.MockRouter, case: str
) -> None:
    mcp, _ = app
    mock_allowing_fhir(fhir_mock)
    empty = httpx.Response(200, json={"resourceType": "Bundle", "entry": []})
    patient = {"resource": {"resourceType": "Patient", "id": PATIENT_ID}}
    if case == "no_care_team":
        fhir_mock.get("/CareTeam").mock(return_value=empty)
    elif case == "not_found":
        fhir_mock.get("/Patient").mock(return_value=empty)
    elif case == "ambiguous":
        fhir_mock.get("/Patient").mock(
            return_value=httpx.Response(
                200, json={"resourceType": "Bundle", "entry": [patient, patient]}
            )
        )
    token = claims(practitioner=None) if case == "no_practitioner" else claims()
    result = await call(
        mcp, token, "find_patient", {"identifier_value": CODICE_FISCALE, "purpose_of_use": "TREAT"}
    )
    assert result.is_error is False
    assert result.structured_content["matched"] is False
    assert result.structured_content["patient_id"] is None


async def test_find_patient_denied_for_researcher(app, fhir_mock: respx.MockRouter) -> None:
    mcp, _ = app
    token = claims(roles=["idp-researcher"], purposes=["RESEARCH"])
    result = await call(
        mcp,
        token,
        "find_patient",
        {"identifier_value": CODICE_FISCALE, "purpose_of_use": "RESEARCH"},
    )
    assert result.is_error is True
    assert len(fhir_mock.calls) == 0


@pytest.mark.parametrize(
    "value", ["", "MARIO", "TSTRSS80A01H501", "TSTRSS80A01H501XX", "TSTRSS80Z01H501X", "*"]
)
def test_codice_fiscale_format_enforced(value: str) -> None:
    with pytest.raises(ValidationError):
        FindPatientInput(identifier_value=value, purpose_of_use="TREAT")  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "overrides",
    [
        {"since": "1899-01-01"},
        {"limit": 0},
        {"limit": 201},
        {"since": "2024-02-01", "until": "2024-01-01"},
    ],
)
def test_encounter_input_bounds(overrides: dict[str, Any]) -> None:
    args = {"patient_id": PATIENT_ID, "since": "2020-01-01", "purpose_of_use": "TREAT", **overrides}
    with pytest.raises(ValidationError):
        GetEncountersInput.model_validate(args)


async def test_medications_merge_requests_and_statements(app, fhir_mock: respx.MockRouter) -> None:
    mcp, _ = app
    mock_allowing_fhir(fhir_mock)
    result = await call(
        mcp, claims(), "get_medications", {"patient_id": PATIENT_ID, "purpose_of_use": "TREAT"}
    )
    meds = result.structured_content["medications"]
    by_id = {m["id"]: m for m in meds}
    # Inline code, _include'd Medication, contained Medication.
    assert by_id["medreq-test-0001"]["medication"]["code"] == "A10BA02"
    assert by_id["medreq-test-0002"]["medication"]["code"] == "C10AA05"
    assert by_id["medstmt-test-0001"]["medication"]["code"] == "N02BE01"
    assert by_id["medstmt-test-0001"]["source"] == "statement"
    assert by_id["medreq-test-0001"]["source"] == "prescription"
    # A reference to a Medication the server didn't include is dropped, never guessed.
    assert "medstmt-test-0002" not in by_id
    # Newest first across both sources.
    dates = [m["date"] for m in meds if m["date"]]
    assert dates == sorted(dates, reverse=True)
    sent = [str(c.request.url) for c in fhir_mock.calls]
    assert any("_include=MedicationRequest%3Amedication" in u for u in sent)
    assert any("_include=MedicationStatement%3Amedication" in u for u in sent)


async def test_obscured_medication_resource_hides_referencing_request(
    app, fhir_mock: respx.MockRouter
) -> None:
    from tests.conftest import bundle_route

    mcp, _ = app
    mock_allowing_fhir(fhir_mock)
    fhir_mock.get("/Consent").mock(
        side_effect=bundle_route(
            {
                "resourceType": "Bundle",
                "entry": [
                    {
                        "resource": {
                            "resourceType": "Consent",
                            "status": "active",
                            "provision": {
                                "type": "permit",
                                "provision": [
                                    {
                                        "type": "deny",
                                        "data": [
                                            {"reference": {"reference": "Medication/med-test-1"}}
                                        ],
                                    }
                                ],
                            },
                        }
                    }
                ],
            }
        )
    )
    result = await call(
        mcp, claims(), "get_medications", {"patient_id": PATIENT_ID, "purpose_of_use": "TREAT"}
    )
    ids = [m["id"] for m in result.structured_content["medications"]]
    assert "medreq-test-0002" not in ids
    assert "medreq-test-0001" in ids
