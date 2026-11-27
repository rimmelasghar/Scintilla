"""Typed FHIR search builders. Inputs are already validated; no string-built URLs.

Builders return a list of (name, value) pairs so a parameter can repeat,
e.g. ``date=ge…&date=le…``.
"""

from __future__ import annotations

import re
from datetime import date

_FHIR_ID = re.compile(r"^[A-Za-z0-9\-.]{1,64}$")
_LOINC = re.compile(r"^[0-9]{1,7}-[0-9]$")

LOINC_SYSTEM = "http://loinc.org"

SearchParams = list[tuple[str, str]]


def _check_id(value: str) -> str:
    # Defence in depth: tool input models already enforce this pattern.
    if not _FHIR_ID.fullmatch(value):
        raise ValueError("invalid FHIR id")
    return value


def observation_by_loinc(
    *, patient_id: str, loinc_codes: list[str], since: date, until: date | None, count: int
) -> SearchParams:
    for code in loinc_codes:
        if not _LOINC.fullmatch(code):
            raise ValueError("invalid LOINC code")
    params: SearchParams = [
        ("patient", _check_id(patient_id)),
        ("code", ",".join(f"{LOINC_SYSTEM}|{c}" for c in loinc_codes)),
        ("date", f"ge{since.isoformat()}"),
    ]
    if until is not None:
        params.append(("date", f"le{until.isoformat()}"))
    params += [("_sort", "-date"), ("_count", str(count))]
    return params


def care_team_membership(*, patient_id: str, practitioner_id: str) -> SearchParams:
    return [
        ("patient", _check_id(patient_id)),
        ("participant", f"Practitioner/{_check_id(practitioner_id)}"),
        ("status", "active"),
        ("_count", "1"),
    ]


def active_consents(*, patient_id: str) -> SearchParams:
    return [("patient", _check_id(patient_id)), ("status", "active"), ("_count", "50")]
