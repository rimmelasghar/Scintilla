"""PostgreSQL audit store against the compose stack (ADR-0004).

Needs ``docker compose -f deploy/docker/compose.dev.yml up -d`` and migrations
applied (the compose ``migrate`` service does this).
"""

from __future__ import annotations

import asyncio
import uuid
from datetime import UTC, datetime

import asyncpg
import pytest

from scintilla.audit.postgres import PostgresAuditStore
from scintilla.audit.store import AuditEntry, AuditPhase, ChainVerifier
from tests.integration.conftest import APP_DB_URL, db_settings

pytestmark = pytest.mark.integration


def entry(tool: str = "get_lab_history") -> AuditEntry:
    return AuditEntry(
        phase=AuditPhase.ATTEMPT,
        correlation_id=uuid.uuid4().hex,
        timestamp=datetime.now(UTC),
        subject="integration-test-user",
        client_id="integration-test",
        org=None,
        tool=tool,
    )


async def test_concurrent_appends_form_one_chain() -> None:
    stores = [PostgresAuditStore(db_settings()) for _ in range(3)]
    try:
        await asyncio.gather(*(s.append(entry()) for s in stores for _ in range(10)))
        verifier = ChainVerifier()
        async for record in stores[0].scan():
            assert verifier.feed(record), f"chain broken at {verifier.first_bad_sequence}"
        assert verifier.count >= 30
    finally:
        for s in stores:
            await s.aclose()


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE audit.audit_record SET hash = repeat('0', 64)",
        "DELETE FROM audit.audit_record",
        "TRUNCATE audit.audit_record",
        "DROP TABLE audit.audit_record",
        "ALTER TABLE audit.audit_record DISABLE TRIGGER ALL",
    ],
)
async def test_app_role_cannot_mutate_audit(statement: str) -> None:
    store = PostgresAuditStore(db_settings())
    await store.append(entry())
    await store.aclose()

    conn = await asyncpg.connect(APP_DB_URL)
    try:
        with pytest.raises(asyncpg.PostgresError):
            await conn.execute(statement)
    finally:
        await conn.close()


async def test_app_role_grants_are_exactly_select_insert() -> None:
    conn = await asyncpg.connect(APP_DB_URL)
    try:
        rows = await conn.fetch(
            "SELECT privilege_type FROM information_schema.role_table_grants "
            "WHERE table_schema = 'audit' AND table_name = 'audit_record' "
            "AND grantee = current_user"
        )
    finally:
        await conn.close()
    assert {r["privilege_type"] for r in rows} == {"SELECT", "INSERT"}
