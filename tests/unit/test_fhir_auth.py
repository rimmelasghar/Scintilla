"""Scintilla's own FHIR service credentials (ADR-0002)."""

from __future__ import annotations

import base64
from typing import Any

import httpx
import pytest
import respx
from pydantic import SecretStr

from scintilla.config import FhirSettings
from scintilla.errors import UpstreamError
from scintilla.fhir.auth import ServiceTokenProvider
from scintilla.fhir.client import FhirClient
from tests.conftest import (
    FHIR_BASE,
    build,
    call,
    claims,
    lab_args,
    make_settings,
    mock_allowing_fhir,
)

TOKEN_URL = "http://localhost:8081/token"


def cc_settings(**overrides: Any) -> FhirSettings:
    values: dict[str, Any] = {
        "base_url": FHIR_BASE,
        "auth_mode": "client_credentials",
        "token_url": TOKEN_URL,
        "client_id": "scintilla-test",
        "client_secret": SecretStr("unit-test-fhir-secret-not-real"),
        "scope": "system/*.read",
    }
    values.update(overrides)
    return FhirSettings(**values)


def token_response(
    token: str = "service-token-1",  # noqa: S107 - fake test token
    expires_in: int = 300,
) -> httpx.Response:
    return httpx.Response(
        200, json={"access_token": token, "token_type": "Bearer", "expires_in": expires_in}
    )


async def test_token_request_uses_basic_auth_and_is_cached() -> None:
    provider = ServiceTokenProvider(cc_settings())
    with respx.mock(assert_all_mocked=True) as mock:
        route = mock.post(TOKEN_URL).mock(return_value=token_response())
        assert await provider.token() == "service-token-1"
        assert await provider.token() == "service-token-1"
    await provider.aclose()

    assert route.call_count == 1
    request = route.calls[0].request
    expected = base64.b64encode(b"scintilla-test:unit-test-fhir-secret-not-real").decode()
    assert request.headers["authorization"] == f"Basic {expected}"
    body = request.content.decode()
    assert "grant_type=client_credentials" in body
    assert "scope=system" in body


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(401, json={"error": "invalid_client"}),
        httpx.Response(200, json={"token_type": "Bearer"}),
        httpx.Response(200, json={"access_token": "t", "token_type": "mac"}),
        httpx.Response(200, json={"access_token": "t", "token_type": "Bearer", "expires_in": 5}),
        httpx.Response(200, text="not json"),
        httpx.Response(302, headers={"Location": "http://attacker.invalid/"}),
    ],
)
async def test_bad_token_responses_fail_closed(response: httpx.Response) -> None:
    provider = ServiceTokenProvider(cc_settings())
    with respx.mock(assert_all_mocked=True) as mock:
        mock.post(TOKEN_URL).mock(return_value=response)
        with pytest.raises(UpstreamError):
            await provider.token()
    await provider.aclose()


async def test_secret_and_token_not_in_repr() -> None:
    provider = ServiceTokenProvider(cc_settings())
    assert "unit-test-fhir-secret" not in repr(provider)
    await provider.aclose()


async def test_fhir_gets_service_token_and_refreshes_on_401() -> None:
    settings = cc_settings()
    client = FhirClient(settings, credentials=ServiceTokenProvider(settings))
    with respx.mock(assert_all_mocked=True) as mock:
        mock.post(TOKEN_URL).mock(side_effect=[token_response("old"), token_response("new")])
        fhir = mock.get(f"{FHIR_BASE}/Observation").mock(
            side_effect=[
                httpx.Response(401),
                httpx.Response(200, json={"resourceType": "Bundle", "entry": []}),
            ]
        )
        await client.search("Observation", [("patient", "p1")])
    await client.aclose()

    sent = [c.request.headers["authorization"] for c in fhir.calls]
    assert sent == ["Bearer old", "Bearer new"]


async def test_end_to_end_sends_service_token_never_client_token(audit_store) -> None:
    settings = make_settings(fhir=cc_settings())
    mcp, deps = build(settings, audit_store)
    try:
        with respx.mock(
            base_url=FHIR_BASE, assert_all_mocked=True, assert_all_called=False
        ) as mock:
            mock.post(TOKEN_URL).mock(return_value=token_response("svc-token"))
            mock_allowing_fhir(mock)
            result = await call(mcp, claims(), "get_lab_history", lab_args())
            fhir_calls = [c for c in mock.calls if c.request.url.path.startswith("/fhir")]
    finally:
        await deps.fhir.aclose()

    assert result.is_error is False
    assert fhir_calls
    for c in fhir_calls:
        assert c.request.headers["authorization"] == "Bearer svc-token"
        assert "opaque-test-token" not in str(c.request.headers)
