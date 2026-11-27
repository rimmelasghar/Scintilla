"""Every registered tool, scanned for narrative, free-text and identifier leakage."""

from __future__ import annotations

import logging

import pytest
import respx

from scintilla.policy.models import DisclosureLevel, Role
from scintilla.tools import all_specs
from tests.conftest import (
    CODICE_FISCALE,
    FIXTURE_IDENTIFIERS,
    INJECTION_MARKERS,
    PATIENT_ID,
    call,
    mock_allowing_fhir,
    token_for,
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
    result = await call(mcp, token_for(tool), tool, valid_args()[tool])
    assert result.is_error is False, result.content
    text = str(result.structured_content)
    for marker in FORBIDDEN:
        assert marker not in text, (tool, marker)


def _research_level(tool: str) -> str | None:
    level = all_specs()[tool].policy.role_disclosure.get(Role.RESEARCHER)
    return level.value if level is not None else None


@pytest.mark.parametrize(
    "tool",
    sorted(n for n, s in all_specs().items() if s.policy.allowed_purposes >= {"RESEARCH"}),
)
async def test_research_output_is_never_identified(
    app, fhir_mock: respx.MockRouter, tool: str
) -> None:
    mcp, _ = app
    mock_allowing_fhir(fhir_mock)
    args = {**valid_args()[tool], "purpose_of_use": "RESEARCH"}
    token = token_for(tool, roles=["idp-researcher"], purposes=["RESEARCH"])
    result = await call(mcp, token, tool, args)
    assert result.is_error is False, result.content
    text = str(result.structured_content)
    assert PATIENT_ID not in text
    for raw_id in ("cond-test-0001", "medreq-test-0001", "enc-test-0001", "allergy-test-0001"):
        assert raw_id not in text
    level = result.structured_content["provenance"]["disclosure_level"]
    assert level in {"PSEUDONYMISED", "AGGREGATE_ONLY"}
    assert level == _research_level(tool)


AGGREGATE_TOOLS = sorted(
    name
    for name, spec in all_specs().items()
    if set(spec.policy.role_disclosure.values()) == {DisclosureLevel.AGGREGATE_ONLY}
)


def test_aggregate_tool_set_is_known() -> None:
    assert AGGREGATE_TOOLS == ["evaluate_quality_measure", "list_quality_measures"]


@pytest.mark.parametrize("tool", AGGREGATE_TOOLS)
async def test_aggregate_tools_never_return_patient_references(
    app, fhir_mock: respx.MockRouter, tool: str
) -> None:
    mcp, _ = app
    mock_allowing_fhir(fhir_mock)
    result = await call(mcp, token_for(tool), tool, valid_args()[tool])
    assert result.is_error is False, result.content
    text = str(result.structured_content)
    assert "Patient/" not in text
    assert PATIENT_ID not in text
    assert result.structured_content["provenance"]["disclosure_level"] == "AGGREGATE_ONLY"


@pytest.mark.parametrize("tool", sorted(all_specs()))
async def test_logs_and_audit_hold_no_identifiers(
    app, fhir_mock: respx.MockRouter, audit_store, caplog: pytest.LogCaptureFixture, tool: str
) -> None:
    mcp, _ = app
    mock_allowing_fhir(fhir_mock)
    caplog.set_level(logging.DEBUG)
    result = await call(mcp, token_for(tool), tool, valid_args()[tool])
    assert result.is_error is False, result.content

    logged = "\n".join(f"{r.getMessage()} {r.__dict__}" for r in caplog.records)
    audited = "".join(r.model_dump_json() for r in audit_store.records)
    for marker in (*FIXTURE_IDENTIFIERS, PATIENT_ID, CODICE_FISCALE):
        assert marker not in logged, (tool, marker)
        assert marker not in audited, (tool, marker)
