# ADR-0004: Append-only, hash-chained audit that fails closed

Status: Accepted · Date: 2026-11-27

## Context
Every AI access to health data must be accountable to a DPO and an auditor. An audit trail that can be skipped, edited or deleted is not evidence.

## Decision
- `AuditMiddleware` sits outside rate limiting and authorization, so every call is recorded, denials included.
- Each call gets two records. The *attempt* record is written before any check or data access. The *outcome* record holds the decision, reason code, disclosure level, counts and timing.
- If the attempt write fails, the call is denied. If the outcome write fails on a successful call, the result is withheld. Audit errors are never swallowed.
- Records hold pseudonymised patient ids and an allowlisted argument summary. They never hold clear identifiers or returned clinical payloads.
- Each record stores `hash = SHA-256(prev_hash || canonical_json(entry))`.
- The store interface exposes `append` only.

## Consequences
- v0.1 ships `InMemoryAuditStore` only. A non-durable trail is not an audit trail, so `python -m scintilla` refuses to start outside `ENV=dev`.
- The Postgres store (next slice) needs INSERT-only grants, covered by a test. It must also serialise appends (advisory lock or a chain-head row) so concurrent replicas can't fork the chain.
