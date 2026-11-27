"""Approved measure registry (ADR-0005, AGENTS.md rule 16).

Only measures listed here can run. Each entry pins the Measure and Library
canonical URLs and versions plus the SHA-256 of the CQL source, which is checked
against the engine's Library before every evaluation. The registry file comes
from config and is validated at startup; a malformed entry stops the server.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, TypeAdapter

DEFAULT_REGISTRY = Path(__file__).parent / "approved_measures.json"

MeasureId = str
_MEASURE_ID_PATTERN = r"^[a-z][a-z0-9\-]{2,63}$"
_VERSION_PATTERN = r"^[0-9]+\.[0-9]+\.[0-9]+$"


class ApprovedMeasure(BaseModel):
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
    reviewer: str = Field(min_length=2, max_length=200)
    approved_on: date


class MeasureRegistry:
    def __init__(self, measures: list[ApprovedMeasure]) -> None:
        ids = [m.id for m in measures]
        if len(set(ids)) != len(ids):
            raise ValueError("duplicate measure id in registry")
        self._by_id = {m.id: m for m in measures}

    @classmethod
    def load(cls, path: Path | None = None) -> MeasureRegistry:
        raw = json.loads((path or DEFAULT_REGISTRY).read_text(encoding="utf-8"))
        return cls(TypeAdapter(list[ApprovedMeasure]).validate_python(raw))

    def get(self, measure_id: str) -> ApprovedMeasure | None:
        return self._by_id.get(measure_id)

    def all(self) -> list[ApprovedMeasure]:
        return sorted(self._by_id.values(), key=lambda m: m.id)
