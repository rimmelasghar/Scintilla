"""Tool registry. Add each tool module's SPEC here."""

from __future__ import annotations

from scintilla.registry import ToolSpec
from scintilla.tools import conditions, encounters, medications, observations, patient, quality


def all_specs() -> dict[str, ToolSpec]:
    specs: dict[str, ToolSpec] = {}
    for spec in (
        patient.FIND_SPEC,
        patient.SUMMARY_SPEC,
        observations.SPEC,
        conditions.SPEC,
        medications.SPEC,
        encounters.SPEC,
        quality.LIST_SPEC,
        quality.EVALUATE_SPEC,
    ):
        if spec.name in specs:
            raise ValueError(f"duplicate tool name: {spec.name}")
        specs[spec.name] = spec
    return specs
