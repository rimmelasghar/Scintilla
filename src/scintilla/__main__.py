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

    if settings.env is not Environment.DEV:
        # The only audit store in v0.1 is in memory. A non-durable trail is not an
        # audit trail, so non-dev environments refuse to start (ADR-0004).
        log.error("refusing to start: no durable audit store is available outside env=dev")
        return 2

    from scintilla.app import create_app

    mcp, _ = create_app(settings, audit_store=InMemoryAuditStore())
    log.warning("dev mode: in-memory audit trail, synthetic data only")
    mcp.run(transport="http", host=settings.host, port=settings.port)
    return 0


if __name__ == "__main__":
    sys.exit(main())
