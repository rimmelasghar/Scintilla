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


def active_consents(*, patient_id: str, count: int = 50) -> SearchParams:
    return [("patient", _check_id(patient_id)), ("status", "active"), ("_count", str(count))]


def _check_codes(values: list[str]) -> str:
    for value in values:
        if not _TOKEN.fullmatch(value):
            raise ValueError("invalid token value")
    return ",".join(values)


_TOKEN = re.compile(r"^[a-z][a-z\-]{1,30}$")
_IDENTIFIER_VALUE = re.compile(r"^[A-Z0-9]{1,32}$")


def patient_by_id(*, patient_id: str) -> SearchParams:
    return [("_id", _check_id(patient_id)), ("_count", "1")]


def patient_by_identifier(*, system: str, value: str) -> SearchParams:
    if not _IDENTIFIER_VALUE.fullmatch(value):
        raise ValueError("invalid identifier value")
    return [("identifier", f"{system}|{value}"), ("_count", "2")]


def conditions(*, patient_id: str, clinical_status: list[str], count: int) -> SearchParams:
    params: SearchParams = [("patient", _check_id(patient_id))]
    if clinical_status:
        params.append(("clinical-status", _check_codes(clinical_status)))
    params += [("_sort", "-recorded-date"), ("_count", str(count))]
    return params


def allergies(*, patient_id: str, count: int) -> SearchParams:
    return [
        ("patient", _check_id(patient_id)),
        ("clinical-status", "active"),
        ("_count", str(count)),
    ]


def medication_requests(*, patient_id: str, status: list[str], count: int) -> SearchParams:
    params: SearchParams = [("patient", _check_id(patient_id))]
    if status:
        params.append(("status", _check_codes(status)))
    params += [
        ("_include", "MedicationRequest:medication"),
        ("_sort", "-authoredon"),
        ("_count", str(count)),
    ]
    return params


def medication_statements(*, patient_id: str, status: list[str], count: int) -> SearchParams:
    params: SearchParams = [("patient", _check_id(patient_id))]
    if status:
        params.append(("status", _check_codes(status)))
    params += [
        ("_include", "MedicationStatement:medication"),
        ("_sort", "-effective"),
        ("_count", str(count)),
    ]
    return params


def encounters(*, patient_id: str, since: date, until: date | None, count: int) -> SearchParams:
    params: SearchParams = [
        ("patient", _check_id(patient_id)),
        ("date", f"ge{since.isoformat()}"),
    ]
    if until is not None:
        params.append(("date", f"le{until.isoformat()}"))
    params += [("_sort", "-date"), ("_count", str(count))]
    return params
