"""Deny-by-default and the authorization matrix (AGENTS.md §5).

Never weaken these tests to make CI pass.
"""

from __future__ import annotations

from typing import Any

import httpx
import pytest
import respx

from scintilla.audit.store import AuditOutcome, AuditPhase, InMemoryAuditStore
from scintilla.config import Settings
from scintilla.policy.engine import DenyAllPolicy
from scintilla.tools import all_specs
from tests.conftest import build, call, claims, lab_args, mock_allowing_fhir, valid_args

# A valid argument set per registered tool. A new tool without an entry here
# fails test_every_tool_has_deny_all_coverage, so coverage can't be forgotten.
VALID_ARGS: dict[str, dict[str, Any]] = valid_args()


def test_every_tool_has_deny_all_coverage() -> None:
    assert set(all_specs()) == set(VALID_ARGS)


@pytest.mark.parametrize("tool", sorted(VALID_ARGS))
async def test_deny_all_policy_makes_zero_outbound_calls(
    tool: str, settings: Settings, audit_store: InMemoryAuditStore, fhir_mock: respx.MockRouter
) -> None:
    mcp, deps = build(settings, audit_store, policy=DenyAllPolicy())
    try:
        result = await call(mcp, claims(), tool, VALID_ARGS[tool])
    finally:
        await deps.fhir.aclose()

    assert result.is_error is True
    assert "policy_deny_all" in result.content[0].text
    assert len(fhir_mock.calls) == 0
    outcome = audit_store.records[-1].entry
    assert outcome.phase is AuditPhase.OUTCOME
    assert outcome.outcome is AuditOutcome.DENIED


@pytest.mark.parametrize(
    ("token_kwargs", "arg_overrides", "reason"),
    [
        (
            {"roles": ["idp-quality"], "purposes": ["QUALITY"]},
            {"purpose_of_use": "QUALITY"},
            "purpose_not_allowed",
        ),
        ({"roles": ["idp-quality"], "purposes": ["TREAT"]}, {}, "role_not_allowed"),
        ({"roles": ["unmapped-idp-role"]}, {}, "role_not_allowed"),
        ({"roles": []}, {}, "role_not_allowed"),
        ({"purposes": []}, {}, "purpose_not_allowed"),
        # Purpose in the argument can only narrow what the token grants.
        ({"purposes": ["TREAT"]}, {"purpose_of_use": "RESEARCH"}, "purpose_not_allowed"),
        ({"roles": ["idp-researcher"], "purposes": ["TREAT"]}, {}, "role_not_allowed"),
        ({"scopes": ["other.scope"]}, {}, "missing_scope"),
    ],
)
async def test_local_denials_make_no_fhir_calls(
    app,
    fhir_mock: respx.MockRouter,
    audit_store: InMemoryAuditStore,
    token_kwargs: dict[str, Any],
    arg_overrides: dict[str, Any],
    reason: str,
) -> None:
    mcp, _ = app
    mock_allowing_fhir(fhir_mock)

    result = await call(mcp, claims(**token_kwargs), "get_lab_history", lab_args(**arg_overrides))

    assert result.is_error is True
    assert reason in result.content[0].text
    assert len(fhir_mock.calls) == 0
    assert audit_store.records[-1].entry.reason.value == reason


async def test_missing_purpose_argument_is_rejected(app, fhir_mock: respx.MockRouter) -> None:
    mcp, _ = app
    args = lab_args()
    del args["purpose_of_use"]
    result = await call(mcp, claims(), "get_lab_history", args)
    assert result.is_error is True
    assert len(fhir_mock.calls) == 0


async def test_no_care_relationship_denies(app, fhir_mock: respx.MockRouter) -> None:
    mcp, _ = app
    mock_allowing_fhir(fhir_mock)
    fhir_mock.get("/CareTeam").mock(
        return_value=httpx.Response(200, json={"resourceType": "Bundle", "entry": []})
    )
    result = await call(mcp, claims(), "get_lab_history", lab_args())

    assert result.is_error is True
    assert "no_care_relationship" in result.content[0].text
    assert all("/Observation" not in str(c.request.url) for c in fhir_mock.calls)


async def test_caller_without_practitioner_claim_denied(app, fhir_mock: respx.MockRouter) -> None:
    mcp, _ = app
    mock_allowing_fhir(fhir_mock)
    result = await call(mcp, claims(practitioner=None), "get_lab_history", lab_args())
    assert result.is_error is True
    assert "no_care_relationship" in result.content[0].text
    assert len(fhir_mock.calls) == 0


async def test_consent_opt_out_denies(app, fhir_mock: respx.MockRouter) -> None:
    mcp, _ = app
    mock_allowing_fhir(fhir_mock)
    fhir_mock.get("/Consent").mock(
        return_value=httpx.Response(
            200,
            json={
                "resourceType": "Bundle",
                "entry": [
                    {
                        "resource": {
                            "resourceType": "Consent",
                            "id": "consent-test-1",
                            "status": "active",
                            "provision": {"type": "deny"},
                        }
                    }
                ],
            },
        )
    )
    result = await call(mcp, claims(), "get_lab_history", lab_args())
    assert result.is_error is True
    assert "consent_denied" in result.content[0].text
    assert all("/Observation" not in str(c.request.url) for c in fhir_mock.calls)


async def test_policy_upstream_failure_denies(app, fhir_mock: respx.MockRouter) -> None:
    mcp, _ = app
    fhir_mock.get("/CareTeam").mock(return_value=httpx.Response(500))
    result = await call(mcp, claims(), "get_lab_history", lab_args())
    assert result.is_error is True
    assert "policy_error" in result.content[0].text
    assert all("/Observation" not in str(c.request.url) for c in fhir_mock.calls)


async def test_unauthenticated_call_denied(app, fhir_mock: respx.MockRouter) -> None:
    mcp, _ = app
    result = await call(mcp, None, "get_lab_history", lab_args())
    assert result.is_error is True
    assert "unauthenticated" in result.content[0].text
    assert len(fhir_mock.calls) == 0


async def test_client_token_never_forwarded_to_fhir(app, fhir_mock: respx.MockRouter) -> None:
    mcp, _ = app
    mock_allowing_fhir(fhir_mock)
    result = await call(mcp, claims(), "get_lab_history", lab_args())
    assert result.is_error is False
    assert fhir_mock.calls
    for c in fhir_mock.calls:
        assert "authorization" not in {k.lower() for k in c.request.headers}
        assert "opaque-test-token" not in str(c.request.url)


async def test_errors_carry_a_real_correlation_id(app, audit_store, fhir_mock) -> None:
    import re

    mcp, _ = app
    result = await call(mcp, claims(roles=["idp-quality"]), "get_lab_history", lab_args())
    match = re.search(r"correlation_id=([0-9a-f]{32})\)", result.content[0].text)
    assert match is not None, result.content[0].text
    assert match.group(1) == audit_store.records[-1].entry.correlation_id
