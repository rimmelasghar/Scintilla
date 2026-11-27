"""Verify the audit hash chain: ``python -m scintilla.audit.verify``.

Exit code 0 when the chain is intact, 1 when tampering or a gap is detected,
2 on configuration errors. Prints counts and the first bad sequence only.
"""

from __future__ import annotations

import asyncio
import sys

from pydantic import ValidationError

from scintilla.audit.postgres import PostgresAuditStore
from scintilla.audit.store import ChainVerifier
from scintilla.config import Settings


async def _verify(settings: Settings) -> int:
    store = PostgresAuditStore(settings.db)
    verifier = ChainVerifier()
    try:
        async for record in store.scan():
            if not verifier.feed(record):
                break
    finally:
        await store.aclose()
    if verifier.ok:
        print(f"audit chain intact: {verifier.count} records")
        return 0
    print(f"audit chain BROKEN at sequence {verifier.first_bad_sequence}")
    return 1


def main() -> int:
    try:
        settings = Settings()
    except ValidationError:
        print("invalid settings", file=sys.stderr)
        return 2
    if settings.db.url is None:
        print("db.url is required", file=sys.stderr)
        return 2
    return asyncio.run(_verify(settings))


if __name__ == "__main__":
    sys.exit(main())
