"""Audit fails closed (AGENTS.md rule 9)."""

from __future__ import annotations

import re

import respx

from scintilla.audit.store import AuditEntry, AuditPhase, AuditRecord, InMemoryAuditStore
from scintilla.config import Settings
from tests.conftest import build, call, claims, lab_args, mock_allowing_fhir

CLINICAL_VALUE = re.compile(r"(?<![\d.])7\.2(?![\d])")


class FailingStore:
    async def append(self, entry: AuditEntry) -> AuditRecord:
        raise ConnectionError("audit db down")


class FailOnOutcomeStore(InMemoryAuditStore):
    async def append(self, entry: AuditEntry) -> AuditRecord:
        if entry.phase is AuditPhase.OUTCOME:
            raise ConnectionError("audit db down")
        return await super().append(entry)


async def test_attempt_write_failure_denies_with_no_fhir_calls(
    settings: Settings, fhir_mock: respx.MockRouter
) -> None:
    mock_allowing_fhir(fhir_mock)
    mcp, deps = build(settings, FailingStore())
    try:
        result = await call(mcp, claims(), "get_lab_history", lab_args())
    finally:
        await deps.fhir.aclose()

    assert result.is_error is True
    assert "audit_unavailable" in result.content[0].text
    assert len(fhir_mock.calls) == 0


async def test_outcome_write_failure_withholds_result(
    settings: Settings, fhir_mock: respx.MockRouter
) -> None:
    mock_allowing_fhir(fhir_mock)
    mcp, deps = build(settings, FailOnOutcomeStore())
    try:
        result = await call(mcp, claims(), "get_lab_history", lab_args())
    finally:
        await deps.fhir.aclose()

    assert result.is_error is True
    assert "audit_unavailable" in result.content[0].text
    assert result.structured_content is None
    assert "4548-4" not in str(result.content)


async def test_audit_records_hold_no_clear_patient_id_or_payload(
    app, fhir_mock: respx.MockRouter, audit_store: InMemoryAuditStore
) -> None:
    mcp, _ = app
    mock_allowing_fhir(fhir_mock)
    await call(mcp, claims(), "get_lab_history", lab_args())

    dumped = "".join(r.model_dump_json() for r in audit_store.records)
    assert "test-patient-001" not in dumped
    # The lab value 7.2 as a standalone number. A plain substring check also
    # matched timestamp digits such as "17.234", which made the test flaky.
    assert not CLINICAL_VALUE.search(dumped)
    assert "obs-test-0001" not in dumped
    assert audit_store.records[0].entry.patient_pseudonym is not None


def test_audit_store_exposes_no_mutation() -> None:
    store = InMemoryAuditStore()
    public = {name for name in dir(store) if not name.startswith("_")}
    assert public == {"append", "records", "scan"}
    assert isinstance(store.records, tuple)
