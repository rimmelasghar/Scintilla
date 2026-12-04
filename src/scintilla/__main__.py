"""Entrypoint: ``python -m scintilla``."""

from __future__ import annotations

import logging
import sys

from pydantic import ValidationError

from scintilla.audit.store import InMemoryAuditStore
from scintilla.config import Environment, Settings


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    log = logging.getLogger("scintilla")
    try:
        settings = Settings()
    except ValidationError as exc:
        # Print setting names and error types only, never values.
        for err in exc.errors(include_input=False, include_url=False):
            log.error("invalid setting %s: %s", ".".join(map(str, err["loc"])), err["msg"])
        return 2

    from scintilla.app import create_app
    from scintilla.audit.postgres import PostgresAuditStore
    from scintilla.audit.store import AuditStore

    store: AuditStore
    if settings.db.url is not None:
        store = PostgresAuditStore(settings.db)
    elif settings.env is Environment.DEV:
        store = InMemoryAuditStore()
        log.warning("dev mode: in-memory audit trail, synthetic data only")
    else:  # unreachable: Settings requires db.url outside dev
        log.error("refusing to start: no durable audit store configured")
        return 2

    from scintilla.app import UnsafeProfileError

    try:
        mcp, _ = create_app(settings, audit_store=store)
    except UnsafeProfileError as exc:
        log.error("refusing to start: %s", exc)
        return 2
    # FastMCP 4.2.6 defaults Host/Origin protection to off; Scintilla always runs
    # it in strict mode (ARCHITECTURE.md §4.3, DNS-rebinding protection).
    mcp.run(
        transport="http",
        host=settings.host,
        port=settings.port,
        host_origin_protection=True,
        allowed_hosts=settings.host_allowlist,
        allowed_origins=settings.allowed_origins,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
