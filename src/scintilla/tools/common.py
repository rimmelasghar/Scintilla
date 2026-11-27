"""Shared input types and output helpers for tool modules."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from typing import Annotated

from pydantic import StringConstraints

from scintilla.policy.models import DisclosureLevel
from scintilla.registry import Provenance, ToolContext

FhirId = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9\-.]{1,64}$")]

MIN_DATE = date(1900, 1, 1)
PAGE_SIZE = 100


def check_date_range(since: date, until: date | None) -> None:
    today = datetime.now(UTC).date()
    if not MIN_DATE <= since <= today:
        raise ValueError("since out of range")
    if until is not None and not since <= until <= today + timedelta(days=1):
        raise ValueError("until out of range")


def identity(ctx: ToolContext, kind: str, raw_id: str) -> str:
    """The FHIR id at IDENTIFIED; a keyed pseudonym at any lower level."""
    if ctx.disclosure_level is DisclosureLevel.IDENTIFIED:
        return raw_id
    return ctx.pseudonymizer.pseudonym(kind, raw_id)


def provenance(ctx: ToolContext, *, count: int, truncated: bool) -> Provenance:
    return Provenance(
        source=ctx.source,
        retrieved_at=datetime.now(UTC),
        disclosure_level=ctx.disclosure_level,
        result_count=count,
        truncated=truncated,
    )


def nested(prefix: str, fields: frozenset[str] | set[str]) -> set[str]:
    return {f"{prefix}.{name}" for name in fields}
