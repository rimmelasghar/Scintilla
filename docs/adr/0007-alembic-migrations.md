# ADR-0007: Alembic migrations for the audit schema

Status: Accepted · Date: 2026-11-27

## Context
The audit schema and its grants are security controls (ADR-0004). They need versioned, reviewable migrations, and a test must cover them.

## Decision
- Use Alembic with SQLAlchemy's async engine over asyncpg, so no second Postgres driver is needed. The runtime store uses asyncpg directly, without SQLAlchemy.
- Migrations live in `src/scintilla/audit/migrations/` and run with `python -m scintilla.audit.migrate`. The database URL and app role are passed in memory (`Config.attributes`). There's no `alembic.ini` and no credentials on disk.
- Migrations connect as the schema owner (`SCINTILLA_DB__MIGRATION_URL`). The server connects as the app role (`SCINTILLA_DB__URL`), which only has `USAGE` on schema `audit` and `SELECT, INSERT` on `audit.audit_record`.
- A trigger rejects `UPDATE`, `DELETE` and `TRUNCATE` for every role, including the owner.
- Revision `0001` has no downgrade. Dropping the audit trail destroys evidence, so it must never happen through automation.

## Consequences
- Alembic and SQLAlchemy are runtime dependencies only because the image runs migrations. They could move to a separate migration image later.
- Integration tests check the grants and confirm that the app role can't mutate, drop or disable triggers on the audit table.
