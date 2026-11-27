"""Run audit schema migrations: ``python -m scintilla.audit.migrate``.

Connects with ``SCINTILLA_DB__MIGRATION_URL`` (schema owner), separate from the
runtime ``SCINTILLA_DB__URL`` (app role with INSERT and SELECT only).
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path

from alembic import command
from alembic.config import Config
from pydantic import ValidationError

from scintilla.config import Settings

MIGRATIONS_DIR = Path(__file__).parent / "migrations"


def async_url(url: str) -> str:
    for prefix in ("postgresql://", "postgres://"):
        if url.startswith(prefix):
            return "postgresql+asyncpg://" + url[len(prefix) :]
    if url.startswith("postgresql+asyncpg://"):
        return url
    raise ValueError("db url must be a postgresql:// URL")


def alembic_config(settings: Settings) -> Config:
    if settings.db.migration_url is None:
        raise ValueError("db.migration_url is required to run migrations")
    cfg = Config()
    cfg.set_main_option("script_location", str(MIGRATIONS_DIR))
    # attributes, not main options: avoids configparser interpolation and keeps
    # the URL out of anything Alembic might print.
    cfg.attributes["url"] = async_url(settings.db.migration_url.get_secret_value())
    cfg.attributes["app_role"] = settings.db.app_role
    return cfg


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
    log = logging.getLogger("scintilla.audit.migrate")
    try:
        settings = Settings()
        cfg = alembic_config(settings)
    except (ValidationError, ValueError) as exc:
        count = len(exc.errors()) if isinstance(exc, ValidationError) else 1
        log.error("invalid migration settings (%d problem(s)); check db.migration_url", count)
        return 2
    command.upgrade(cfg, "head")
    log.info("audit schema is at head")
    return 0


if __name__ == "__main__":
    sys.exit(main())
