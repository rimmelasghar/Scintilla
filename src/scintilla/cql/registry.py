"""Measure registry (ADR-0005, ADR-0013, AGENTS.md rule 16).

Only measures listed here can run, and outside dev only those whose status is
``validated``: a validation record names at least two clinical reviewers, the
date, and the evidence (a passing run of ``python -m scintilla.cql.validate``
on the measure's synthetic cohort). ``draft`` measures run only in dev;
``retired`` ones never run. Each entry pins the Measure and Library
canonical URLs and versions plus the SHA-256 of the CQL source, which is checked
against the engine's Library before every evaluation. The registry file comes
from config and is validated at startup; a malformed entry stops the server.
"""

from __future__ import annotations

import json
from datetime import date
from enum import StrEnum
from pathlib import Path
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, TypeAdapter, model_validator

DEFAULT_REGISTRY = Path(__file__).parent / "approved_measures.json"

MeasureId = str
_MEASURE_ID_PATTERN = r"^[a-z][a-z0-9\-]{2,63}$"
_VERSION_PATTERN = r"^[0-9]+\.[0-9]+\.[0-9]+$"


class MeasureStatus(StrEnum):
    DRAFT = "draft"
    VALIDATED = "validated"
    RETIRED = "retired"


class Validation(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    reviewers: list[str] = Field(
        min_length=2, description="Clinicians/epidemiologists who signed off"
    )
    validated_on: date
    evidence: str = Field(min_length=10, max_length=500, description="Validation report reference")
    cohort: str = Field(pattern=r"^[A-Za-z0-9._/-]+\.json$", description="Cohort spec that passed")


class ApprovedMeasure(BaseModel):
    """A registry entry. Only ``validated`` entries are approved for production."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str = Field(pattern=_MEASURE_ID_PATTERN)
    version: str = Field(pattern=_VERSION_PATTERN)
    title_it: str = Field(min_length=3, max_length=200)
    title_en: str = Field(min_length=3, max_length=200)
    description: str = Field(min_length=10, max_length=1000)
    measure_url: HttpUrl
    library_url: HttpUrl
    library_version: str = Field(pattern=_VERSION_PATTERN)
    library_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    status: MeasureStatus
    author: str = Field(min_length=2, max_length=200)
    source: str = Field(min_length=5, max_length=500, description="Indicator definition it follows")
    validation: Validation | None = None

    @model_validator(mode="after")
    def _validated_needs_record(self) -> Self:
        if self.status is MeasureStatus.VALIDATED and self.validation is None:
            raise ValueError(f"{self.id}: a validated measure needs a validation record")
        return self


class MeasureRegistry:
    def __init__(self, measures: list[ApprovedMeasure]) -> None:
        ids = [m.id for m in measures]
        if len(set(ids)) != len(ids):
            raise ValueError("duplicate measure id in registry")
        self._by_id = {m.id: m for m in measures}

    @classmethod
    def load(cls, path: Path | None = None, *, allow_drafts: bool = False) -> MeasureRegistry:
        """Load and validate. Retired entries never load; drafts only with allow_drafts (dev)."""
        raw = json.loads((path or DEFAULT_REGISTRY).read_text(encoding="utf-8"))
        entries = TypeAdapter(list[ApprovedMeasure]).validate_python(raw)
        allowed = {MeasureStatus.VALIDATED} | ({MeasureStatus.DRAFT} if allow_drafts else set())
        return cls([m for m in entries if m.status in allowed])

    def get(self, measure_id: str) -> ApprovedMeasure | None:
        return self._by_id.get(measure_id)

    def all(self) -> list[ApprovedMeasure]:
        return sorted(self._by_id.values(), key=lambda m: m.id)
