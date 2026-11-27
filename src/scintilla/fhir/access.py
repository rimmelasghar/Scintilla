"""Defensive accessors for untrusted FHIR JSON."""

from __future__ import annotations

from typing import Any


def as_dict(value: object) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def as_list(value: object) -> list[Any]:
    return value if isinstance(value, list) else []


def first_code(concept: object) -> str | None:
    """First `coding.code` of a CodeableConcept, for status-like value sets."""
    for coding in as_list(as_dict(concept).get("coding")):
        code = as_dict(coding).get("code")
        if isinstance(code, str):
            return code
    return None


def reference_id(reference: object, resource_type: str) -> str | None:
    """`Patient/123` -> `123` when the type matches; anything else -> None."""
    ref = as_dict(reference).get("reference")
    if not isinstance(ref, str):
        return None
    prefix = f"{resource_type}/"
    return ref[len(prefix) :] if ref.startswith(prefix) else None
