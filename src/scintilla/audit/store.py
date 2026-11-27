"""Append-only, hash-chained audit trail (ADR-0004, ARCHITECTURE.md §6.6).

Records hold who, what, why, decision and outcome. They never hold returned
clinical payloads or clear-text patient identifiers.

v0.1 ships an in-memory store for dev and tests. It is not durable, so the
server refuses to start outside env=dev until the Postgres store lands.
The Postgres store must serialise appends (advisory lock or a single chain-head
row) so concurrent replicas can't fork the chain.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
from datetime import datetime
from enum import StrEnum
from typing import Protocol

from pydantic import BaseModel, ConfigDict, Field

from scintilla.policy.models import DisclosureLevel, PurposeOfUse, ReasonCode

GENESIS_HASH = "0" * 64


class AuditPhase(StrEnum):
    ATTEMPT = "attempt"  # written before authorization or any data access
    OUTCOME = "outcome"  # written after the call, whatever happened


class AuditOutcome(StrEnum):
    SUCCESS = "success"
    DENIED = "denied"
    ERROR = "error"


class AuditEntry(BaseModel):
    """The content of one record, before chaining."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    phase: AuditPhase
    correlation_id: str
    timestamp: datetime
    subject: str | None
    client_id: str | None
    org: str | None
    tool: str
    # Argument summary with patient identifiers already pseudonymised.
    arguments: dict[str, str | int | list[str] | None] = Field(default_factory=dict)
    patient_pseudonym: str | None = None
    purpose: PurposeOfUse | None = None
    outcome: AuditOutcome | None = None
    reason: ReasonCode | None = None
    disclosure_level: DisclosureLevel | None = None
    resource_count: int | None = None
    duration_ms: int | None = None


class AuditRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    sequence: int
    entry: AuditEntry
    prev_hash: str
    hash: str


class AuditStore(Protocol):
    async def append(self, entry: AuditEntry) -> AuditRecord:
        """Append one record. Must raise on any failure; callers fail closed."""
        ...


def canonical(entry: AuditEntry) -> bytes:
    return json.dumps(
        entry.model_dump(mode="json"), sort_keys=True, separators=(",", ":"), ensure_ascii=True
    ).encode()


def chain_hash(prev_hash: str, entry: AuditEntry) -> str:
    return hashlib.sha256(prev_hash.encode() + canonical(entry)).hexdigest()


def verify_chain(records: list[AuditRecord]) -> bool:
    prev = GENESIS_HASH
    for expected_seq, record in enumerate(records):
        if record.sequence != expected_seq or record.prev_hash != prev:
            return False
        if chain_hash(prev, record.entry) != record.hash:
            return False
        prev = record.hash
    return True


class InMemoryAuditStore:
    """Dev/test store. Exposes no update or delete operation by design."""

    def __init__(self) -> None:
        self._records: list[AuditRecord] = []
        self._lock = asyncio.Lock()

    async def append(self, entry: AuditEntry) -> AuditRecord:
        async with self._lock:
            prev = self._records[-1].hash if self._records else GENESIS_HASH
            record = AuditRecord(
                sequence=len(self._records),
                entry=entry,
                prev_hash=prev,
                hash=chain_hash(prev, entry),
            )
            self._records.append(record)
            return record

    @property
    def records(self) -> tuple[AuditRecord, ...]:
        return tuple(self._records)
