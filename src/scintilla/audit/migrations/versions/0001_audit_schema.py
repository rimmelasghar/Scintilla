"""Append-only audit schema (ADR-0004).

Revision ID: 0001
Revises:
Create Date: 2026-11-27

Grants are part of the migration and covered by an integration test:
the app role gets USAGE on the schema and SELECT, INSERT on the table, and
nothing else. A trigger rejects UPDATE, DELETE and TRUNCATE for every role,
including the owner, as a second line of defence.
"""

from __future__ import annotations

import re

from alembic import context, op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

_ROLE = re.compile(r"^[a-z_][a-z0-9_]{0,62}$")


def _app_role() -> str:
    role = context.config.attributes["app_role"]
    if not isinstance(role, str) or not _ROLE.fullmatch(role):
        raise ValueError("invalid app role name")
    return f'"{role}"'


def upgrade() -> None:
    role = _app_role()
    op.execute("CREATE SCHEMA IF NOT EXISTS audit")
    op.execute("REVOKE ALL ON SCHEMA audit FROM PUBLIC")
    op.execute(
        """
        CREATE TABLE audit.audit_record (
            sequence    bigint      PRIMARY KEY CHECK (sequence >= 0),
            prev_hash   char(64)    NOT NULL,
            hash        char(64)    NOT NULL UNIQUE,
            entry       jsonb       NOT NULL,
            recorded_at timestamptz NOT NULL DEFAULT now()
        )
        """
    )
    op.execute(
        """
        CREATE FUNCTION audit.reject_mutation() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'audit records are append-only';
        END
        $$
        """
    )
    op.execute(
        "CREATE TRIGGER audit_record_no_update_delete BEFORE UPDATE OR DELETE "
        "ON audit.audit_record FOR EACH ROW EXECUTE FUNCTION audit.reject_mutation()"
    )
    op.execute(
        "CREATE TRIGGER audit_record_no_truncate BEFORE TRUNCATE "
        "ON audit.audit_record FOR EACH STATEMENT EXECUTE FUNCTION audit.reject_mutation()"
    )
    op.execute("REVOKE ALL ON audit.audit_record FROM PUBLIC")
    op.execute(f"GRANT USAGE ON SCHEMA audit TO {role}")
    op.execute(f"GRANT SELECT, INSERT ON audit.audit_record TO {role}")


def downgrade() -> None:
    # Dropping the audit trail would destroy evidence. Never automated.
    raise RuntimeError("the audit schema has no downgrade; archive and remove it manually")
