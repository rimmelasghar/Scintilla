"""FHIR R4 ``AuditEvent`` export (ARCHITECTURE.md §6.6).

Follows the shape of IHE BALP where it can without clinical payloads: the
patient appears only as a pseudonym, and arguments as the allowlisted summary.

``python -m scintilla.audit.export`` writes one AuditEvent per line (NDJSON)
to stdout, for a customer's SIEM or audit repository.
"""

from __future__ import annotations

import asyncio
import json
import sys
from typing import Any

from pydantic import ValidationError

from scintilla.audit.postgres import PostgresAuditStore
from scintilla.audit.store import AuditOutcome, AuditPhase, AuditRecord
from scintilla.config import Settings
from scintilla.policy.models import PurposeOfUse

_EVENT_TYPE = {
    "system": "http://terminology.hl7.org/CodeSystem/audit-event-type",
    "code": "rest",
    "display": "RESTful Operation",
}
_TOOL_SYSTEM = "urn:scintilla:tool"
_REASON_SYSTEM = "urn:scintilla:reason"
_PSEUDONYM_SYSTEM = "urn:scintilla:pseudonym"
_SUBJECT_SYSTEM = "urn:scintilla:subject"

# HL7 v3 ActReason codes for each purpose of use.
_PURPOSE_CODES = {
    PurposeOfUse.TREAT: "TREAT",
    PurposeOfUse.QUALITY: "HQUALIMP",
    PurposeOfUse.RESEARCH: "HRESCH",
}

# AuditEvent.outcome: 0 success, 4 minor failure (denied), 8 serious failure.
_OUTCOME_CODES = {
    AuditOutcome.SUCCESS: "0",
    AuditOutcome.DENIED: "4",
    AuditOutcome.ERROR: "8",
}


def to_audit_event(record: AuditRecord) -> dict[str, Any]:
    entry = record.entry
    event: dict[str, Any] = {
        "resourceType": "AuditEvent",
        "id": f"scintilla-{record.sequence}",
        "type": _EVENT_TYPE,
        "subtype": [{"system": _TOOL_SYSTEM, "code": entry.tool}],
        "action": "E",
        "recorded": entry.timestamp.isoformat(),
        "agent": [
            {
                "requestor": True,
                "who": {
                    "identifier": {"system": _SUBJECT_SYSTEM, "value": entry.subject or "unknown"}
                },
                "altId": entry.client_id,
            }
        ],
        "source": {"observer": {"display": "scintilla"}},
        "extension": [
            {"url": "urn:scintilla:audit-phase", "valueCode": entry.phase.value},
            {"url": "urn:scintilla:correlation-id", "valueString": entry.correlation_id},
            {"url": "urn:scintilla:chain-hash", "valueString": record.hash},
        ],
    }
    if entry.purpose is not None:
        event["purposeOfEvent"] = [
            {
                "coding": [
                    {
                        "system": "http://terminology.hl7.org/CodeSystem/v3-ActReason",
                        "code": _PURPOSE_CODES[entry.purpose],
                    }
                ]
            }
        ]
    if entry.phase is AuditPhase.OUTCOME and entry.outcome is not None:
        event["outcome"] = _OUTCOME_CODES[entry.outcome]
        if entry.reason is not None:
            event["outcomeDesc"] = entry.reason.value
    entities: list[dict[str, Any]] = []
    if entry.patient_pseudonym is not None:
        entities.append(
            {
                "what": {
                    "identifier": {"system": _PSEUDONYM_SYSTEM, "value": entry.patient_pseudonym}
                },
                "type": {
                    "system": "http://terminology.hl7.org/CodeSystem/audit-entity-type",
                    "code": "1",
                    "display": "Person",
                },
                "role": {
                    "system": "http://terminology.hl7.org/CodeSystem/object-role",
                    "code": "1",
                    "display": "Patient",
                },
            }
        )
    if entry.arguments:
        entities.append(
            {
                "type": {"system": _REASON_SYSTEM, "code": "query-parameters"},
                "detail": [
                    {"type": name, "valueString": json.dumps(value, sort_keys=True)}
                    for name, value in sorted(entry.arguments.items())
                ],
            }
        )
    if entities:
        event["entity"] = entities
    return event


async def _export(settings: Settings) -> int:
    store = PostgresAuditStore(settings.db)
    try:
        async for record in store.scan():
            sys.stdout.write(json.dumps(to_audit_event(record), separators=(",", ":")) + "\n")
    finally:
        await store.aclose()
    return 0


def main() -> int:
    try:
        settings = Settings()
    except ValidationError:
        sys.stderr.write("invalid settings\n")
        return 2
    if settings.db.url is None:
        sys.stderr.write("db.url is required\n")
        return 2
    return asyncio.run(_export(settings))


if __name__ == "__main__":
    sys.exit(main())
