"""PostgreSQL audit store (ADR-0004).

The app role has INSERT and SELECT on ``audit.audit_record`` and nothing else;
a trigger also rejects UPDATE, DELETE and TRUNCATE for every role, owner
included. Appends are serialised with a transaction-scoped advisory lock, so
concurrent replicas extend one chain instead of forking it.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator

import asyncpg

from scintilla.audit.store import GENESIS_HASH, AuditEntry, AuditRecord, canonical, chain_hash
from scintilla.config import DbSettings

logger = logging.getLogger(__name__)

# Arbitrary constant shared by every replica: "scintilla audit chain".
_CHAIN_LOCK_KEY = 0x5C1A_0D17

_HEAD_SQL = "SELECT sequence, hash FROM audit.audit_record ORDER BY sequence DESC LIMIT 1"
_INSERT_SQL = (
    "INSERT INTO audit.audit_record (sequence, prev_hash, hash, entry) "
    "VALUES ($1, $2, $3, $4::jsonb)"
)
_SCAN_SQL = (
    "SELECT sequence, prev_hash, hash, entry::text AS entry FROM audit.audit_record "
    "WHERE sequence >= $1 ORDER BY sequence LIMIT $2"
)


class PostgresAuditStore:
    def __init__(self, settings: DbSettings) -> None:
        if settings.url is None:
            raise ValueError("db.url is required")
        self._settings = settings
        self._pool: asyncpg.Pool | None = None
        self._pool_lock = asyncio.Lock()

    def __repr__(self) -> str:
        return "PostgresAuditStore(url=**********)"

    async def _get_pool(self) -> asyncpg.Pool:
        async with self._pool_lock:
            if self._pool is None:
                assert self._settings.url is not None  # noqa: S101 - checked in __init__
                self._pool = await asyncpg.create_pool(
                    dsn=self._settings.url.get_secret_value(),
                    min_size=self._settings.pool_min,
                    max_size=self._settings.pool_max,
                    command_timeout=self._settings.command_timeout_s,
                )
            return self._pool

    async def aclose(self) -> None:
        if self._pool is not None:
            await self._pool.close()
            self._pool = None

    async def ping(self) -> bool:
        try:
            pool = await self._get_pool()
            async with pool.acquire() as conn:
                return bool(await conn.fetchval("SELECT 1"))
        except Exception as exc:  # noqa: BLE001 - readiness reports, never raises
            logger.warning("audit db not ready", extra={"error_type": type(exc).__name__})
            return False

    async def append(self, entry: AuditEntry) -> AuditRecord:
        pool = await self._get_pool()
        async with pool.acquire() as conn, conn.transaction():
            await conn.execute("SELECT pg_advisory_xact_lock($1)", _CHAIN_LOCK_KEY)
            head = await conn.fetchrow(_HEAD_SQL)
            sequence = 0 if head is None else int(head["sequence"]) + 1
            prev = GENESIS_HASH if head is None else str(head["hash"])
            digest = chain_hash(prev, entry)
            await conn.execute(_INSERT_SQL, sequence, prev, digest, canonical(entry).decode())
        return AuditRecord(sequence=sequence, entry=entry, prev_hash=prev, hash=digest)

    async def scan(self, *, batch: int = 1000) -> AsyncIterator[AuditRecord]:
        """Every record in chain order, for verification and export."""
        pool = await self._get_pool()
        next_seq = 0
        while True:
            async with pool.acquire() as conn:
                rows = await conn.fetch(_SCAN_SQL, next_seq, batch)
            if not rows:
                return
            for row in rows:
                yield AuditRecord(
                    sequence=int(row["sequence"]),
                    prev_hash=str(row["prev_hash"]),
                    hash=str(row["hash"]),
                    entry=AuditEntry.model_validate_json(row["entry"]),
                )
            next_seq = int(rows[-1]["sequence"]) + 1
