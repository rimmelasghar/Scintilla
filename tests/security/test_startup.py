"""Unsafe production configuration must stop startup (AGENTS.md rule 7, §5)."""

from __future__ import annotations

from typing import Any

import pytest
from pydantic import SecretStr, ValidationError

from scintilla.__main__ import main
from scintilla.auth.verifier import UnsafeAuthConfigError, build_verifier
from scintilla.config import (
    AuthSettings,
    DbSettings,
    Environment,
    FhirSettings,
    RedisSettings,
)
from tests.conftest import make_settings


def prod_overrides(**auth_overrides: Any) -> dict[str, Any]:
    auth: dict[str, Any] = {
        "issuer": "https://idp.test.invalid/realms/test",
        "jwks_uri": "https://idp.test.invalid/realms/test/certs",
        "role_mapping": {"idp-clinician": "clinician"},
    }
    auth.update(auth_overrides)
    return {
        "env": Environment.PROD,
        "public_url": "https://scintilla.test.invalid/mcp",
        "auth": AuthSettings(**auth),
        "fhir": prod_fhir(),
        "db": DbSettings(url=SecretStr("postgresql://app@db.test.invalid/scintilla")),
        "redis": RedisSettings(url=SecretStr("rediss://redis.test.invalid:6380/0")),
    }


def prod_fhir(**overrides: Any) -> FhirSettings:
    values: dict[str, Any] = {
        "base_url": "https://fhir.test.invalid/fhir",
        "auth_mode": "client_credentials",
        "token_url": "https://idp.test.invalid/token",
        "client_id": "test-client",
        "client_secret": SecretStr("unit-test-fhir-secret-not-real"),
    }
    values.update(overrides)
    return FhirSettings(**values)


def test_valid_prod_settings_pass_validation() -> None:
    assert make_settings(**prod_overrides()).env is Environment.PROD


@pytest.mark.parametrize("env", [Environment.PROD, Environment.STAGING])
def test_dev_static_token_refused_outside_dev(env: Environment) -> None:
    overrides = prod_overrides(dev_static_token=SecretStr("unit-test-static-token-not-secret"))
    overrides["env"] = env
    with pytest.raises(ValidationError, match="dev_static_token"):
        make_settings(**overrides)


def test_dev_cql_flag_refused_in_prod() -> None:
    with pytest.raises(ValidationError, match="enable_dev_cql"):
        make_settings(**prod_overrides(), enable_dev_cql=True)


def test_auth_disabled_refused_in_prod() -> None:
    with pytest.raises(ValidationError, match="issuer"):
        make_settings(**prod_overrides(issuer=None, jwks_uri=None))


def test_plain_http_fhir_refused_in_prod() -> None:
    overrides = prod_overrides()
    overrides["fhir"] = prod_fhir(base_url="http://fhir.test.invalid/fhir")
    with pytest.raises(ValidationError, match="https"):
        make_settings(**overrides)


def test_plain_http_token_url_refused_in_prod() -> None:
    overrides = prod_overrides()
    overrides["fhir"] = prod_fhir(token_url="http://idp.test.invalid/token")
    with pytest.raises(ValidationError, match="token_url"):
        make_settings(**overrides)


def test_private_key_jwt_accepted_in_prod() -> None:
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    key = ec.generate_private_key(ec.SECP384R1())
    key_pem = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ).decode()
    overrides = prod_overrides()
    overrides["fhir"] = prod_fhir(
        auth_mode="private_key_jwt",
        client_secret=None,
        private_key=SecretStr(key_pem),
        key_id="prod-key-1",
        signing_algorithm="ES384",
    )
    assert make_settings(**overrides).fhir.auth_mode == "private_key_jwt"


def test_client_credentials_need_all_parts() -> None:
    with pytest.raises(ValidationError, match="client_credentials"):
        prod_fhir(client_secret=None)


def test_missing_fhir_service_credentials_refused_in_prod() -> None:
    overrides = prod_overrides()
    overrides["fhir"] = FhirSettings(base_url="https://fhir.test.invalid/fhir")  # type: ignore[arg-type]
    with pytest.raises(ValidationError, match="service credentials"):
        make_settings(**overrides)


@pytest.mark.parametrize("algorithm", ["HS256", "none", "RS1"])
def test_non_asymmetric_algorithms_refused(algorithm: str) -> None:
    with pytest.raises(ValidationError, match="algorithm"):
        make_settings(auth=AuthSettings(algorithm=algorithm))


@pytest.mark.parametrize(
    "key", ["too-short", "change-me-change-me-change-me-change-me", "placeholder" * 4]
)
def test_weak_or_placeholder_hmac_key_refused(key: str) -> None:
    from scintilla.config import DeidSettings

    with pytest.raises(ValidationError, match="hmac_key"):
        make_settings(deid=DeidSettings(hmac_key=SecretStr(key)))


def test_verifier_refuses_static_token_even_if_validation_bypassed() -> None:
    base = make_settings()
    forged = base.model_copy(update={"env": Environment.PROD})  # skips validators
    with pytest.raises(UnsafeAuthConfigError):
        build_verifier(forged)


def test_secrets_not_in_repr() -> None:
    s = make_settings()
    text = repr(s) + str(s) + s.model_dump_json()
    assert "unit-test-hmac-key" not in text
    assert "unit-test-static-token" not in text


def test_missing_db_refused_in_prod() -> None:
    overrides = prod_overrides()
    overrides["db"] = DbSettings()
    with pytest.raises(ValidationError, match=r"db.url"):
        make_settings(**overrides)


def test_missing_redis_refused_in_prod() -> None:
    overrides = prod_overrides()
    overrides["redis"] = RedisSettings()
    with pytest.raises(ValidationError, match="redis"):
        make_settings(**overrides)


def test_main_refuses_to_start_outside_dev_without_db(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SCINTILLA_ENV", "prod")
    monkeypatch.setenv("SCINTILLA_PUBLIC_URL", "https://scintilla.test.invalid/mcp")
    monkeypatch.setenv("SCINTILLA_AUTH__ISSUER", "https://idp.test.invalid/realms/test")
    monkeypatch.setenv("SCINTILLA_AUTH__JWKS_URI", "https://idp.test.invalid/certs")
    monkeypatch.setenv("SCINTILLA_FHIR__BASE_URL", "https://fhir.test.invalid/fhir")
    monkeypatch.setenv("SCINTILLA_FHIR__AUTH_MODE", "client_credentials")
    monkeypatch.setenv("SCINTILLA_FHIR__TOKEN_URL", "https://idp.test.invalid/token")
    monkeypatch.setenv("SCINTILLA_FHIR__CLIENT_ID", "test-client")
    monkeypatch.setenv("SCINTILLA_FHIR__CLIENT_SECRET", "unit-test-fhir-secret-not-real")
    monkeypatch.setenv("SCINTILLA_DEID__HMAC_KEY", "unit-test-hmac-key-0123456789abcdef")
    assert main() == 2


def test_main_fails_on_invalid_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SCINTILLA_ENV", "prod")
    assert main() == 2
