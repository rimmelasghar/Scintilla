from __future__ import annotations

import pytest

from scintilla.auth.principal import Principal
from scintilla.policy.consent import ConsentResult
from scintilla.policy.engine import PolicyRequest, RuleBasedPolicy
from scintilla.policy.models import DisclosureLevel, PurposeOfUse, ReasonCode, Role
from scintilla.tools.observations import SPEC


class Care:
    def __init__(self, result: bool | Exception) -> None:
        self.result = result
        self.calls = 0

    async def has_relationship(self, principal: Principal, patient_id: str) -> bool:
        self.calls += 1
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


class Consent:
    def __init__(self, result: bool) -> None:
        self.result = result

    async def evaluate(self, patient_id: str, purpose: PurposeOfUse) -> ConsentResult:
        return ConsentResult(permitted=self.result)


def principal(
    roles: set[Role], purposes: set[PurposeOfUse], scopes: set[str] | None = None
) -> Principal:
    return Principal(
        subject="test-user",
        client_id="test-client",
        org=None,
        roles=frozenset(roles),
        scopes=frozenset(scopes if scopes is not None else {"scintilla.read"}),
        purposes=frozenset(purposes),
        practitioner_id="test-practitioner-001",
    )


def req(p: Principal, purpose: PurposeOfUse = PurposeOfUse.TREAT) -> PolicyRequest:
    return PolicyRequest(
        principal=p, tool=SPEC.policy, purpose=purpose, patient_id="test-patient-001"
    )


async def test_clinician_treat_identified() -> None:
    engine = RuleBasedPolicy(care=Care(True), consent=Consent(True))
    d = await engine.decide(req(principal({Role.CLINICIAN}, {PurposeOfUse.TREAT})))
    assert d.allow and d.disclosure_level is DisclosureLevel.IDENTIFIED


async def test_researcher_capped_at_pseudonymised() -> None:
    engine = RuleBasedPolicy(care=Care(True), consent=Consent(True))
    d = await engine.decide(
        req(principal({Role.RESEARCHER}, {PurposeOfUse.RESEARCH}), PurposeOfUse.RESEARCH)
    )
    assert d.allow and d.disclosure_level is DisclosureLevel.PSEUDONYMISED


async def test_multiple_roles_pick_role_matching_purpose() -> None:
    engine = RuleBasedPolicy(care=Care(True), consent=Consent(True))
    p = principal({Role.CLINICIAN, Role.RESEARCHER}, {PurposeOfUse.TREAT, PurposeOfUse.RESEARCH})
    d = await engine.decide(req(p, PurposeOfUse.RESEARCH))
    assert d.disclosure_level is DisclosureLevel.PSEUDONYMISED


@pytest.mark.parametrize(
    ("p", "purpose", "reason"),
    [
        (
            principal({Role.CLINICIAN}, {PurposeOfUse.TREAT}, scopes=set()),
            PurposeOfUse.TREAT,
            ReasonCode.MISSING_SCOPE,
        ),
        (principal({Role.CLINICIAN}, set()), PurposeOfUse.TREAT, ReasonCode.PURPOSE_NOT_ALLOWED),
        (
            principal({Role.VENDOR_APP}, {PurposeOfUse.TREAT}),
            PurposeOfUse.TREAT,
            ReasonCode.ROLE_NOT_ALLOWED,
        ),
        (
            principal({Role.QUALITY_ANALYST}, {PurposeOfUse.QUALITY}),
            PurposeOfUse.QUALITY,
            ReasonCode.PURPOSE_NOT_ALLOWED,
        ),
        (principal(set(), {PurposeOfUse.TREAT}), PurposeOfUse.TREAT, ReasonCode.ROLE_NOT_ALLOWED),
    ],
)
async def test_local_denials_skip_remote_checks(
    p: Principal, purpose: PurposeOfUse, reason: ReasonCode
) -> None:
    care = Care(True)
    engine = RuleBasedPolicy(care=care, consent=Consent(True))
    d = await engine.decide(req(p, purpose))
    assert not d.allow and d.reason is reason
    assert care.calls == 0


async def test_care_and_consent_denials() -> None:
    p = principal({Role.CLINICIAN}, {PurposeOfUse.TREAT})
    no_care = await RuleBasedPolicy(care=Care(False), consent=Consent(True)).decide(req(p))
    assert no_care.reason is ReasonCode.NO_CARE_RELATIONSHIP
    opted_out = await RuleBasedPolicy(care=Care(True), consent=Consent(False)).decide(req(p))
    assert opted_out.reason is ReasonCode.CONSENT_DENIED


async def test_checker_exception_is_deny() -> None:
    p = principal({Role.CLINICIAN}, {PurposeOfUse.TREAT})
    d = await RuleBasedPolicy(care=Care(RuntimeError("boom")), consent=Consent(True)).decide(req(p))
    assert not d.allow and d.reason is ReasonCode.POLICY_ERROR
