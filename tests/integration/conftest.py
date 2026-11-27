"""Integration fixtures: the local compose stack only (AGENTS.md rule 2).

Connection details match deploy/docker/compose.dev.yml. The passwords there
are local dev placeholders for a throwaway stack, not secrets.
"""

from __future__ import annotations

import os

import pytest
from pydantic import SecretStr

from scintilla.config import DbSettings

APP_DB_URL = os.environ.get(
    "SCINTILLA_IT_APP_DB_URL", "postgresql://scintilla_app:dev-only-app@localhost:5432/scintilla"
)
FHIR_BASE_URL = os.environ.get("SCINTILLA_IT_FHIR_URL", "http://localhost:8080/fhir")
REDIS_URL = os.environ.get("SCINTILLA_IT_REDIS_URL", "redis://localhost:6379/0")

_LOCAL_HOSTS = ("localhost", "127.0.0.1")


def _assert_local(url: str) -> None:
    if not any(f"@{h}" in url or f"//{h}" in url for h in _LOCAL_HOSTS):
        pytest.exit("integration tests run only against the local compose stack", returncode=2)


for _url in (APP_DB_URL, FHIR_BASE_URL, REDIS_URL):
    _assert_local(_url)


def db_settings() -> DbSettings:
    return DbSettings(url=SecretStr(APP_DB_URL))
