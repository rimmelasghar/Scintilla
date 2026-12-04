"""SMART Backend Services (private_key_jwt), ADR-0011.

Keys are generated per test run and never written to the repo (AGENTS.md rule 18).
"""

from __future__ import annotations

from typing import Any
from urllib.parse import parse_qs

import httpx
import jwt
import pytest
import respx
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from pydantic import SecretStr, ValidationError

from scintilla.config import FhirSettings
from scintilla.fhir.auth import ServiceTokenProvider
from scintilla.fhir.smart import ASSERTION_TYPE, load_private_key, public_jwks
from tests.conftest import FHIR_BASE

TOKEN_URL = "http://localhost:8081/token"


def pem(key: Any) -> SecretStr:
    return SecretStr(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        ).decode()
    )


@pytest.fixture(scope="module")
def rsa_key() -> rsa.RSAPrivateKey:
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.fixture(scope="module")
def ec_key() -> ec.EllipticCurvePrivateKey:
    return ec.generate_private_key(ec.SECP384R1())


def smart_settings(key_pem: SecretStr, algorithm: str = "RS384", **kw: Any) -> FhirSettings:
    values: dict[str, Any] = {
        "base_url": FHIR_BASE,
        "auth_mode": "private_key_jwt",
        "token_url": TOKEN_URL,
        "client_id": "scintilla-test",
        "private_key": key_pem,
        "key_id": "test-key-1",
        "signing_algorithm": algorithm,
        "scope": "system/*.rs",
    }
    values.update(kw)
    return FhirSettings(**values)


@pytest.mark.parametrize("algorithm", ["RS384", "ES384"])
async def test_token_request_carries_signed_assertion(
    rsa_key: rsa.RSAPrivateKey, ec_key: ec.EllipticCurvePrivateKey, algorithm: str
) -> None:
    key = rsa_key if algorithm == "RS384" else ec_key
    provider = ServiceTokenProvider(smart_settings(pem(key), algorithm))
    with respx.mock(assert_all_mocked=True) as mock:
        route = mock.post(TOKEN_URL).mock(
            return_value=httpx.Response(
                200, json={"access_token": "svc", "token_type": "Bearer", "expires_in": 300}
            )
        )
        assert await provider.token() == "svc"
    await provider.aclose()

    request = route.calls[0].request
    assert "authorization" not in {h.lower() for h in request.headers}
    form = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
    assert form["grant_type"] == "client_credentials"
    assert form["client_assertion_type"] == ASSERTION_TYPE
    assert form["scope"] == "system/*.rs"

    assertion = form["client_assertion"]
    header = jwt.get_unverified_header(assertion)
    assert header == {"alg": algorithm, "kid": "test-key-1", "typ": "JWT"}
    claims = jwt.decode(assertion, key.public_key(), algorithms=[algorithm], audience=TOKEN_URL)
    assert claims["iss"] == claims["sub"] == "scintilla-test"
    assert 0 < claims["exp"] - claims["iat"] <= 300
    assert len(claims["jti"]) == 32


async def test_each_assertion_has_a_fresh_jti(rsa_key: rsa.RSAPrivateKey) -> None:
    provider = ServiceTokenProvider(smart_settings(pem(rsa_key)))
    seen: list[str] = []
    with respx.mock(assert_all_mocked=True) as mock:

        def respond(request: httpx.Request) -> httpx.Response:
            form = parse_qs(request.content.decode())
            seen.append(
                jwt.decode(form["client_assertion"][0], options={"verify_signature": False})["jti"]
            )
            return httpx.Response(
                200, json={"access_token": "t", "token_type": "Bearer", "expires_in": 300}
            )

        mock.post(TOKEN_URL).mock(side_effect=respond)
        await provider.token()
        provider.invalidate()
        await provider.token()
    await provider.aclose()
    assert len(set(seen)) == 2


@pytest.mark.parametrize(
    ("make_key", "algorithm"),
    [
        # A weak key on purpose: the test proves it is refused.
        (lambda: rsa.generate_private_key(public_exponent=65537, key_size=1024), "RS384"),  # noqa: S505
        (lambda: ec.generate_private_key(ec.SECP256R1()), "ES384"),
        (lambda: ec.generate_private_key(ec.SECP384R1()), "RS384"),
    ],
    ids=["rsa-1024", "p256-for-es384", "ec-for-rs384"],
)
def test_weak_or_mismatched_keys_refused(make_key: Any, algorithm: str) -> None:
    key_pem = pem(make_key())
    with pytest.raises(ValidationError) as exc:
        smart_settings(key_pem, algorithm)
    assert "PRIVATE KEY" not in str(exc.value)
    assert key_pem.get_secret_value()[40:80] not in str(exc.value)


def test_garbage_key_refused_without_echo() -> None:
    secretish = SecretStr(
        "-----BEGIN PRIVATE KEY-----\nnot-a-key-TSTSECRET\n-----END PRIVATE KEY-----"
    )
    with pytest.raises(ValidationError) as exc:
        smart_settings(secretish)
    assert "TSTSECRET" not in str(exc.value)


def test_private_key_jwt_needs_all_parts(rsa_key: rsa.RSAPrivateKey) -> None:
    with pytest.raises(ValidationError, match="private_key_jwt"):
        smart_settings(pem(rsa_key), key_id=None)


@pytest.mark.parametrize("algorithm", ["RS384", "ES384"])
def test_public_jwks_has_no_private_parts(
    rsa_key: rsa.RSAPrivateKey, ec_key: ec.EllipticCurvePrivateKey, algorithm: str
) -> None:
    key = rsa_key if algorithm == "RS384" else ec_key
    jwks = public_jwks(load_private_key(pem(key), algorithm), algorithm, "test-key-1")
    (jwk,) = jwks["keys"]
    assert jwk["kid"] == "test-key-1"
    assert jwk["alg"] == algorithm
    assert jwk["use"] == "sig"
    assert not {"d", "p", "q", "dp", "dq", "qi"} & set(jwk)


def test_settings_repr_hides_private_key(rsa_key: rsa.RSAPrivateKey) -> None:
    settings = smart_settings(pem(rsa_key))
    assert "PRIVATE KEY" not in repr(settings) + settings.model_dump_json()
