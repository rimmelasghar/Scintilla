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
- `PostgresAuditStore` (asyncpg) serialises appends with `pg_advisory_xact_lock`, so concurrent replicas extend one chain instead of forking it.
- The app role gets `SELECT, INSERT` only, and a trigger rejects `UPDATE`, `DELETE` and `TRUNCATE` for every role (ADR-0007). Integration tests check both.
- `python -m scintilla.audit.verify` re-checks the whole chain. It exits with code 1 and reports the first bad sequence.
- `python -m scintilla.audit.export` streams FHIR `AuditEvent` NDJSON that holds no clinical payloads.
- `InMemoryAuditStore` is allowed only in `ENV=dev`. Outside dev, settings validation requires `SCINTILLA_DB__URL`.
