from __future__ import annotations

import json
import re

import respx

from scintilla.audit.export import to_audit_event
from scintilla.audit.migrate import async_url
from scintilla.audit.store import ChainVerifier, InMemoryAuditStore
from tests.conftest import PATIENT_ID, call, claims, lab_args, mock_allowing_fhir


async def test_audit_events_carry_no_phi(
    app, fhir_mock: respx.MockRouter, audit_store: InMemoryAuditStore
) -> None:
    mcp, _ = app
    mock_allowing_fhir(fhir_mock)
    await call(mcp, claims(), "get_lab_history", lab_args())
    await call(mcp, claims(roles=["idp-quality"]), "get_lab_history", lab_args())

    events = [to_audit_event(r) async for r in audit_store.scan()]
    assert [e["extension"][0]["valueCode"] for e in events] == [
        "attempt",
        "outcome",
        "attempt",
        "outcome",
    ]
    assert events[1]["outcome"] == "0"
    assert events[3]["outcome"] == "4"
    assert events[3]["outcomeDesc"] == "role_not_allowed"
    assert events[1]["purposeOfEvent"][0]["coding"][0]["code"] == "TREAT"
    patient = events[0]["entity"][0]["what"]["identifier"]["value"]
    assert patient.startswith("v1:patient:")

    dumped = json.dumps(events)
    for marker in (PATIENT_ID, "obs-test-0001", "Rossitest"):
        assert marker not in dumped
    # The lab value 7.2 as a standalone number, not timestamp digits like "17.234".
    assert not re.search(r"(?<![\d.])7\.2(?![\d])", dumped)


async def test_streaming_verifier_reports_first_bad_sequence(
    app, fhir_mock: respx.MockRouter, audit_store: InMemoryAuditStore
) -> None:
    mcp, _ = app
    mock_allowing_fhir(fhir_mock)
    for _ in range(3):
        await call(mcp, claims(), "get_lab_history", lab_args())
    records = list(audit_store.records)
    tampered = records[2].model_copy(
        update={"entry": records[2].entry.model_copy(update={"tool": "other_tool"})}
    )
    verifier = ChainVerifier()
    for record in [*records[:2], tampered, *records[3:]]:
        verifier.feed(record)
    assert not verifier.ok
    assert verifier.first_bad_sequence == 2


def test_async_url_conversion() -> None:
    assert async_url("postgresql://u@h/db") == "postgresql+asyncpg://u@h/db"
    assert async_url("postgres://u@h/db") == "postgresql+asyncpg://u@h/db"
