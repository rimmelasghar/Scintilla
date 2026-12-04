"""FSE 2.0 consent semantics (policy/consent.py, ADR-0010)."""

from __future__ import annotations

from datetime import date
from typing import Any

import pytest

from scintilla.config import ConsentSettings
from scintilla.deid.obscuring import Obscured, is_obscured
from scintilla.policy.consent import ACT_REASON, ConsentError, evaluate
from scintilla.policy.models import PurposeOfUse

TODAY = date(2026, 6, 1)
SCT = "http://snomed.info/sct"
CONF = "http://terminology.hl7.org/CodeSystem/v3-Confidentiality"
OPT_OUT = ConsentSettings()
OPT_IN = ConsentSettings(mode="opt_in")


def consent(
    provision: dict[str, Any], *, status: str = "active", category: str | None = None
) -> dict[str, Any]:
    c: dict[str, Any] = {"resourceType": "Consent", "status": status, "provision": provision}
    if category:
        c["category"] = [{"coding": [{"system": "http://loinc.org", "code": category}]}]
    return c


def purpose(code: str) -> dict[str, str]:
    return {"system": ACT_REASON, "code": code}


def run(consents: list[dict[str, Any]], p: PurposeOfUse = PurposeOfUse.TREAT, s=OPT_OUT) -> Any:
    return evaluate(consents, p, s, today=TODAY)


def test_no_consents_permits_in_opt_out_mode() -> None:
    assert run([]).permitted is True


def test_top_level_deny_without_purpose_blocks_everything() -> None:
    blocked = [consent({"type": "deny"})]
    for p in PurposeOfUse:
        assert run(blocked, p).permitted is False


def test_purpose_specific_opposition_blocks_only_that_purpose() -> None:
    no_research = [consent({"type": "deny", "purpose": [purpose("HRESCH")]})]
    assert run(no_research, PurposeOfUse.RESEARCH).permitted is False
    assert run(no_research, PurposeOfUse.TREAT).permitted is True


@pytest.mark.parametrize(
    "period",
    [{"end": "2026-05-31"}, {"start": "2026-06-02"}],
    ids=["expired", "not-yet-started"],
)
def test_consents_outside_their_period_are_ignored(period: dict[str, str]) -> None:
    assert run([consent({"type": "deny", "period": period})]).permitted is True


def test_inactive_consents_are_ignored() -> None:
    assert run([consent({"type": "deny"}, status="inactive")]).permitted is True


def test_opt_in_needs_consultation_permit_for_treatment() -> None:
    assert run([], s=OPT_IN).permitted is False
    granted = [consent({"type": "permit"}, category="59284-0")]
    assert run(granted, s=OPT_IN).permitted is True
    # A permit of another category doesn't count as consultation consent.
    other = [consent({"type": "permit"}, category="00000-0")]
    assert run(other, s=OPT_IN).permitted is False
    # Opt-in governs treatment consultation only; research falls back to opposition rules.
    assert run([], PurposeOfUse.RESEARCH, s=OPT_IN).permitted is True


def test_opposition_beats_consultation_permit() -> None:
    both = [
        consent({"type": "permit"}, category="59284-0"),
        consent({"type": "deny"}),
    ]
    assert run(both, s=OPT_IN).permitted is False


def test_oscuramento_collects_refs_codes_and_labels() -> None:
    result = run(
        [
            consent(
                {
                    "type": "permit",
                    "provision": [
                        {
                            "type": "deny",
                            "data": [
                                {
                                    "meaning": "instance",
                                    "reference": {"reference": "Observation/o1"},
                                }
                            ],
                        },
                        {
                            "type": "deny",
                            "code": [{"coding": [{"system": SCT, "code": "86406008"}]}],
                        },
                        {
                            "type": "deny",
                            "securityLabel": [
                                {
                                    "system": "http://terminology.hl7.org/CodeSystem/v3-Confidentiality",
                                    "code": "V",
                                }
                            ],
                        },
                    ],
                }
            )
        ]
    )
    assert result.permitted is True
    assert result.obscured_refs == frozenset({"Observation/o1"})
    assert result.obscured_codes == frozenset({"http://snomed.info/sct|86406008"})
    assert result.obscured_labels == frozenset(
        {"http://terminology.hl7.org/CodeSystem/v3-Confidentiality|V"}
    )


def test_nested_deny_naming_nothing_is_an_opposition() -> None:
    assert run([consent({"type": "permit", "provision": [{"type": "deny"}]})]).permitted is False


def test_unparseable_period_raises_so_policy_denies() -> None:
    with pytest.raises(ConsentError):
        run([consent({"type": "deny", "period": {"start": "not-a-date"}})])


def test_is_obscured_matches_each_kind() -> None:
    obscured = Obscured(
        refs=frozenset({"Observation/o1"}),
        codes=frozenset({"http://snomed.info/sct|86406008"}),
        labels=frozenset({"http://terminology.hl7.org/CodeSystem/v3-Confidentiality|V"}),
    )
    assert is_obscured({"resourceType": "Observation", "id": "o1"}, obscured)
    assert is_obscured(
        {
            "resourceType": "Condition",
            "id": "c9",
            "code": {"coding": [{"system": SCT, "code": "86406008"}]},
        },
        obscured,
    )
    assert is_obscured(
        {
            "resourceType": "Encounter",
            "id": "e1",
            "meta": {
                "security": [
                    {
                        "system": "http://terminology.hl7.org/CodeSystem/v3-Confidentiality",
                        "code": "V",
                    }
                ]
            },
        },
        obscured,
    )
    assert not is_obscured({"resourceType": "Observation", "id": "o2"}, obscured)
