"""Coercion of untrusted FHIR values into safe, structured output values.

FHIR content is data, never instructions (AGENTS.md rule 11). Tools don't
pass free text through: they emit codes we validate and labels from our own
terminology tables. These helpers return None for anything that doesn't fit
the expected shape, so unexpected content is dropped rather than echoed.
"""

from __future__ import annotations

import math
import re
from datetime import date, datetime
from typing import Any

from scintilla.policy.models import DisclosureLevel

_UCUM = re.compile(r"^[A-Za-z0-9%/.\[\]{}*^'\-]{1,24}$")
_CODE = re.compile(r"^[A-Za-z0-9.\-]{1,32}$")
_FHIR_ID = re.compile(r"^[A-Za-z0-9\-.]{1,64}$")


def strip_narrative(resource: dict[str, Any]) -> dict[str, Any]:
    """Remove `text` and contained resources' `text` recursively.

    Projection is the primary control; this protects any code path that
    inspects resources before projecting them.
    """
    cleaned = {k: v for k, v in resource.items() if k != "text"}
    contained = cleaned.get("contained")
    if isinstance(contained, list):
        cleaned["contained"] = [strip_narrative(c) for c in contained if isinstance(c, dict)]
    return cleaned


def safe_code(value: object) -> str | None:
    return value if isinstance(value, str) and _CODE.fullmatch(value) else None


def safe_ucum(value: object) -> str | None:
    return value if isinstance(value, str) and _UCUM.fullmatch(value) else None


def safe_fhir_id(value: object) -> str | None:
    return value if isinstance(value, str) and _FHIR_ID.fullmatch(value) else None


def safe_number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def generalise_date(value: object, level: DisclosureLevel) -> str | None:
    """Return an ISO date, or year-month when pseudonymised (ARCHITECTURE.md §6.4)."""
    if not isinstance(value, str):
        return None
    parsed = _parse_fhir_date(value)
    if parsed is None:
        return None
    if level is DisclosureLevel.IDENTIFIED:
        return parsed.isoformat()
    return f"{parsed.year:04d}-{parsed.month:02d}"


def _parse_fhir_date(value: str) -> date | None:
    try:
        if len(value) == 10:
            return date.fromisoformat(value)
        return datetime.fromisoformat(value.replace("Z", "+00:00")).date()
    except ValueError:
        return None
