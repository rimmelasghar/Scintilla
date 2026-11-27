"""Tool registration must fail when a required declaration is missing (rule 17)."""

from __future__ import annotations

import dataclasses
from typing import Any

import pytest
from mcp_types import ToolAnnotations
from pydantic import BaseModel, ConfigDict

from scintilla.registry import Provenance, ToolSpec
from scintilla.tools.observations import SPEC, GetLabHistoryInput


def rebuild(**changes: Any) -> ToolSpec:
    return dataclasses.replace(SPEC, **changes)


def test_real_spec_is_valid() -> None:
    assert rebuild().name == "get_lab_history"


@pytest.mark.parametrize(
    "annotations",
    [
        ToolAnnotations(readOnlyHint=False, idempotentHint=True, openWorldHint=False),
        ToolAnnotations(idempotentHint=True, openWorldHint=False),
        ToolAnnotations(readOnlyHint=True, openWorldHint=False),
        ToolAnnotations(readOnlyHint=True, idempotentHint=True),
        ToolAnnotations(
            readOnlyHint=True, idempotentHint=True, openWorldHint=False, destructiveHint=True
        ),
    ],
)
def test_incomplete_or_unsafe_annotations_rejected(annotations: ToolAnnotations) -> None:
    with pytest.raises(ValueError, match=r"Hint|destructive"):
        rebuild(annotations=annotations)


def test_output_field_outside_allowlist_rejected() -> None:
    allowlist = SPEC.policy.field_allowlist - {"results.value"}
    policy = SPEC.policy.model_copy(update={"field_allowlist": allowlist})
    with pytest.raises(ValueError, match="allowlist"):
        rebuild(policy=policy)


def test_output_without_provenance_rejected() -> None:
    class NoProvenance(BaseModel):
        model_config = ConfigDict(extra="forbid", frozen=True)
        patient: str

    with pytest.raises(ValueError, match="provenance"):
        rebuild(output_model=NoProvenance)


def test_non_forbid_or_mutable_input_rejected() -> None:
    class Loose(GetLabHistoryInput):
        model_config = ConfigDict(extra="allow", frozen=True)

    class Mutable(GetLabHistoryInput):
        model_config = ConfigDict(extra="forbid", frozen=False)

    with pytest.raises(ValueError, match="forbid"):
        rebuild(input_model=Loose)
    with pytest.raises(ValueError, match="frozen"):
        rebuild(input_model=Mutable)


def test_patient_field_cannot_be_audited_in_clear() -> None:
    with pytest.raises(ValueError, match="audit"):
        rebuild(audit_fields=SPEC.audit_fields | {"patient_id"})


def test_patient_scoped_needs_patient_field() -> None:
    policy = SPEC.policy.model_copy(update={"patient_field": None})
    with pytest.raises(ValueError, match="patient_field"):
        rebuild(policy=policy)


def test_provenance_model_is_strict() -> None:
    assert Provenance.model_config.get("extra") == "forbid"
