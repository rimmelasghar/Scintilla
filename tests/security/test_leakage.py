"""Narrative, free-text and identifier leakage (AGENTS.md §5)."""

from __future__ import annotations

import logging

import pytest
import respx

from tests.conftest import (
    FIXTURE_IDENTIFIERS,
    INJECTION_MARKERS,
    PATIENT_ID,
    call,
    claims,
    lab_args,
    mock_allowing_fhir,
)


@pytest.mark.parametrize(
    ("roles", "purpose"), [("idp-clinician", "TREAT"), ("idp-researcher", "RESEARCH")]
)
async def test_output_carries_no_narrative_or_injected_text(
    app, fhir_mock: respx.MockRouter, roles: str, purpose: str
) -> None:
    mcp, _ = app
    mock_allowing_fhir(fhir_mock)
    token = claims(roles=[roles], purposes=[purpose])

    result = await call(mcp, token, "get_lab_history", lab_args(purpose_of_use=purpose))

    assert result.is_error is False
    text = str(result.structured_content) + "".join(c.text for c in result.content)
    for marker in (*INJECTION_MARKERS, *FIXTURE_IDENTIFIERS, "<div", "Practitioner/", "note"):
        assert marker not in text


async def test_logs_contain_no_identifiers(
    app, fhir_mock: respx.MockRouter, caplog: pytest.LogCaptureFixture
) -> None:
    mcp, _ = app
    mock_allowing_fhir(fhir_mock)
    caplog.set_level(logging.DEBUG)

    await call(mcp, claims(), "get_lab_history", lab_args())
    # A denied and an invalid call exercise the error paths too.
    await call(mcp, claims(roles=["idp-quality"]), "get_lab_history", lab_args())
    await call(mcp, claims(), "get_lab_history", lab_args(since="1800-01-01"))

    logged = "\n".join(f"{r.getMessage()} {r.__dict__}" for r in caplog.records)
    for marker in (*FIXTURE_IDENTIFIERS, PATIENT_ID, "opaque-test-token", "obs-test-0001"):
        assert marker not in logged


async def test_validation_errors_do_not_echo_input(app, fhir_mock: respx.MockRouter) -> None:
    mcp, _ = app
    probe = "TSTPROBE-not-a-loinc"
    result = await call(mcp, claims(), "get_lab_history", lab_args(loinc_codes=[probe]))
    assert result.is_error is True
    message = result.content[0].text
    assert "invalid_input" in message
    assert probe not in message
    assert len(fhir_mock.calls) == 0
