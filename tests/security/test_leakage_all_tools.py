"""Every registered tool, scanned for narrative, free-text and identifier leakage."""

from __future__ import annotations

import logging

import pytest
import respx

from scintilla.tools import all_specs
from tests.conftest import (
    CODICE_FISCALE,
    FIXTURE_IDENTIFIERS,
    INJECTION_MARKERS,
    PATIENT_ID,
    call,
    claims,
    mock_allowing_fhir,
    valid_args,
)

FORBIDDEN = (
    *INJECTION_MARKERS,
    *FIXTURE_IDENTIFIERS,
    "<div",
    "Practitioner/",
    "Via Finta",
    "+39",
    "Testopoli",
    "Diabete - note",
    "free text only",
)


@pytest.mark.parametrize("tool", sorted(all_specs()))
async def test_clinician_output_has_no_free_text(
    app, fhir_mock: respx.MockRouter, tool: str
) -> None:
    mcp, _ = app
    mock_allowing_fhir(fhir_mock)
    result = await call(mcp, claims(), tool, valid_args()[tool])
    assert result.is_error is False, result.content
    text = str(result.structured_content)
    for marker in FORBIDDEN:
        assert marker not in text, (tool, marker)


@pytest.mark.parametrize(
    "tool",
    sorted(n for n, s in all_specs().items() if s.policy.allowed_purposes >= {"RESEARCH"}),
)
async def test_research_output_is_pseudonymised(
    app, fhir_mock: respx.MockRouter, tool: str
) -> None:
    mcp, _ = app
    mock_allowing_fhir(fhir_mock)
    args = {**valid_args()[tool], "purpose_of_use": "RESEARCH"}
    token = claims(roles=["idp-researcher"], purposes=["RESEARCH"])
    result = await call(mcp, token, tool, args)
    assert result.is_error is False, result.content
    text = str(result.structured_content)
    assert PATIENT_ID not in text
    for raw_id in ("cond-test-0001", "medreq-test-0001", "enc-test-0001", "allergy-test-0001"):
        assert raw_id not in text
    assert result.structured_content["provenance"]["disclosure_level"] == "PSEUDONYMISED"


@pytest.mark.parametrize("tool", sorted(all_specs()))
async def test_logs_and_audit_hold_no_identifiers(
    app, fhir_mock: respx.MockRouter, audit_store, caplog: pytest.LogCaptureFixture, tool: str
) -> None:
    mcp, _ = app
    mock_allowing_fhir(fhir_mock)
    caplog.set_level(logging.DEBUG)
    await call(mcp, claims(), tool, valid_args()[tool])

    logged = "\n".join(f"{r.getMessage()} {r.__dict__}" for r in caplog.records)
    audited = "".join(r.model_dump_json() for r in audit_store.records)
    for marker in (*FIXTURE_IDENTIFIERS, PATIENT_ID, CODICE_FISCALE):
        assert marker not in logged, (tool, marker)
        assert marker not in audited, (tool, marker)
