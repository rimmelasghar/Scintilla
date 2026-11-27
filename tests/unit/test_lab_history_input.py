from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from pydantic import ValidationError

from scintilla.tools.observations import GetLabHistoryInput
from tests.conftest import lab_args


def parse(**overrides: Any) -> GetLabHistoryInput:
    return GetLabHistoryInput.model_validate(lab_args(**overrides))


def test_valid_defaults() -> None:
    p = parse()
    assert p.limit == 50 and p.until is None


@pytest.mark.parametrize("limit", [1, 200])
def test_limit_boundaries_accepted(limit: int) -> None:
    assert parse(limit=limit).limit == limit


@pytest.mark.parametrize(
    "overrides",
    [
        {"limit": 0},
        {"limit": 201},
        {"loinc_codes": []},
        {"loinc_codes": [f"{i}-0" for i in range(11)]},
        {"loinc_codes": ["4548-4", "4548-4"]},
        {"loinc_codes": ["4548"]},
        {"loinc_codes": ["4548-4; DROP"]},
        {"patient_id": "../Patient/x"},
        {"patient_id": "a" * 65},
        {"patient_id": "x?_count=1000"},
        {"since": "1899-12-31"},
        {"since": (datetime.now(UTC).date() + timedelta(days=2)).isoformat()},
        {"since": "2024-01-02", "until": "2024-01-01"},
        {"purpose_of_use": "MARKETING"},
        {"url": "http://localhost:8080/fhir/Patient"},
        {"query": "Observation?patient=x"},
    ],
)
def test_invalid_inputs_rejected(overrides: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        parse(**overrides)


def test_since_boundary_accepted() -> None:
    assert parse(since="1900-01-01").since.year == 1900
