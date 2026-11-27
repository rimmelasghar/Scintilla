"""Server-level tests for get_lab_history through the in-memory client."""

from __future__ import annotations

import respx

from scintilla.audit.store import AuditOutcome, AuditPhase, InMemoryAuditStore, verify_chain
from tests.conftest import PATIENT_ID, call, claims, lab_args, mock_allowing_fhir


async def test_clinician_gets_identified_results(
    app, fhir_mock: respx.MockRouter, audit_store: InMemoryAuditStore
) -> None:
    mcp, _ = app
    mock_allowing_fhir(fhir_mock)

    result = await call(mcp, claims(), "get_lab_history", lab_args())

    assert result.is_error is False
    data = result.structured_content
    assert data["patient"] == PATIENT_ID
    assert data["provenance"]["disclosure_level"] == "IDENTIFIED"
    assert data["provenance"]["result_count"] == 2
    first = data["results"][0]
    assert first == {
        "id": "obs-test-0001",
        "loinc": "4548-4",
        "label_it": "Emoglobina glicata (HbA1c)",
        "label_en": "Hemoglobin A1c",
        "value": 7.2,
        "unit": "%",
        "interpretation": "H",
        "effective": "2026-03-14",
        "status": "final",
    }
    # Free-text unit failed the UCUM check and was dropped.
    assert data["results"][1]["unit"] is None

    phases = [(r.entry.phase, r.entry.outcome) for r in audit_store.records]
    assert phases == [(AuditPhase.ATTEMPT, None), (AuditPhase.OUTCOME, AuditOutcome.SUCCESS)]
    assert audit_store.records[1].entry.resource_count == 2
    assert verify_chain(list(audit_store.records))


async def test_researcher_gets_pseudonymised_results(app, fhir_mock: respx.MockRouter) -> None:
    mcp, _ = app
    mock_allowing_fhir(fhir_mock)

    token = claims(roles=["idp-researcher"], purposes=["RESEARCH"])
    result = await call(mcp, token, "get_lab_history", lab_args(purpose_of_use="RESEARCH"))

    assert result.is_error is False
    data = result.structured_content
    assert data["patient"].startswith("v1:patient:")
    assert PATIENT_ID not in str(data)
    assert data["results"][0]["id"].startswith("v1:observation:")
    assert data["results"][0]["effective"] == "2026-03"
    assert data["provenance"]["disclosure_level"] == "PSEUDONYMISED"


async def test_tool_is_annotated_read_only(app) -> None:
    from fastmcp import Client

    mcp, _ = app
    async with Client(mcp) as client:
        tools = {t.name: t for t in await client.list_tools()}
    ann = tools["get_lab_history"].annotations
    assert ann is not None
    assert ann.read_only_hint is True
    assert ann.idempotent_hint is True
    assert ann.open_world_hint is False


async def test_consecutive_client_sessions_both_reach_fhir(
    app, fhir_mock: respx.MockRouter
) -> None:
    """FastMCP runs the lifespan per in-memory session; closed clients must reopen."""
    mcp, _ = app
    mock_allowing_fhir(fhir_mock)
    first = await call(mcp, claims(), "get_lab_history", lab_args())
    second = await call(mcp, claims(), "get_lab_history", lab_args())
    assert first.is_error is False
    assert second.is_error is False
