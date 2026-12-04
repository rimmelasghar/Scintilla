"""Application settings.

Settings are read only when ``Settings()`` is constructed (in ``__main__``),
never at import time. Validation fails fast: an unsafe production
configuration must stop the process before it can serve a request.
"""

from __future__ import annotations

from enum import StrEnum
from pathlib import Path
from typing import Literal, Self
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Values that indicate a copied `.env.example` rather than a real secret.
_PLACEHOLDER_MARKERS = ("change-me", "changeme", "placeholder", "example", "xxx", "todo")

# Asymmetric algorithms only. HS* would let anyone holding the shared secret
# mint tokens, and `none` disables verification (AGENTS.md rule 7).
ALLOWED_JWT_ALGORITHMS = frozenset(
    {"RS256", "RS384", "RS512", "PS256", "PS384", "PS512", "ES256", "ES384", "ES512", "EdDSA"}
)


class Environment(StrEnum):
    DEV = "dev"
    STAGING = "staging"
    PROD = "prod"


class AuthSettings(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    issuer: str | None = None
    jwks_uri: HttpUrl | None = None
    algorithm: str = "RS256"
    required_scope: str = "scintilla.read"
    roles_claim: str = "roles"
    purpose_claim: str = "purpose_of_use"
    org_claim: str = "org"
    practitioner_claim: str = "fhir_practitioner"
    # Maps IdP role names to Scintilla roles. Unmapped IdP roles grant nothing.
    role_mapping: dict[str, str] = Field(default_factory=dict)
    # Dev-only static token mode. Refused outside ENV=dev (see Settings validator).
    dev_static_token: SecretStr | None = None
    # FHIR Practitioner id carried by the dev static token (care-relationship checks).
    dev_practitioner_id: str | None = Field(default=None, pattern=r"^[A-Za-z0-9\-.]{1,64}$")


class FhirSettings(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    base_url: HttpUrl = HttpUrl("http://localhost:8080/fhir")
    # Logical name shown in result provenance instead of the URL.
    source_name: str = Field(default="fhir", pattern=r"^[a-z0-9][a-z0-9\-]{0,31}$")
    connect_timeout_s: float = Field(default=3.0, gt=0, le=30)
    read_timeout_s: float = Field(default=15.0, gt=0, le=120)
    max_pages: int = Field(default=5, ge=1, le=20)
    max_resources: int = Field(default=500, ge=1, le=2000)
    max_page_bytes: int = Field(default=2_000_000, ge=10_000, le=20_000_000)
    # Scintilla's own service credentials (ADR-0002). `none` is dev only.
    auth_mode: Literal["none", "client_credentials", "private_key_jwt"] = "none"
    token_url: HttpUrl | None = None
    scope: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_./*:\- ]{1,200}$")
    client_id: str | None = None
    client_secret: SecretStr | None = None
    # SMART Backend Services (private_key_jwt, ADR-0011): PEM private key,
    # its key id as registered with the authorization server, and RS384|ES384.
    private_key: SecretStr | None = None
    key_id: str | None = Field(default=None, pattern=r"^[A-Za-z0-9._\-]{1,128}$")
    signing_algorithm: Literal["RS384", "ES384"] = "RS384"

    @model_validator(mode="after")
    def _check_credentials(self) -> Self:
        if self.auth_mode == "client_credentials" and (
            self.token_url is None or self.client_id is None or self.client_secret is None
        ):
            raise ValueError("client_credentials needs token_url, client_id and client_secret")
        if self.auth_mode == "private_key_jwt":
            if (
                self.token_url is None
                or self.client_id is None
                or self.private_key is None
                or self.key_id is None
            ):
                raise ValueError("private_key_jwt needs token_url, client_id, private_key, key_id")
            # Fail fast on an unusable key; the message never includes key material.
            from scintilla.fhir.smart import load_private_key

            load_private_key(self.private_key, self.signing_algorithm)
        return self


class DeidSettings(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    hmac_key: SecretStr | None = None
    # Prefixed to every pseudonym so a key rotation never silently links
    # or breaks pseudonyms across key versions.
    key_version: str = Field(default="v1", pattern=r"^v[0-9]{1,4}$")
    small_cell_threshold: int = Field(default=10, ge=1, le=1000)


class ConsentSettings(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    # opt_out: access unless the patient opposed it (FSE 2.0 default).
    # opt_in: treatment access also needs an explicit consultation consent.
    mode: Literal["opt_out", "opt_in"] = "opt_out"
    # Consent.category coding that marks the FSE consultation consent.
    consultation_system: str = "http://loinc.org"
    consultation_code: str = "59284-0"
    # More active consents than this for one patient can't be checked: deny.
    max_consents: int = Field(default=50, ge=1, le=500)


class ProfileSettings(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    # Regional HL7 Italia / FSE profile (JSON). Default: the packaged national base.
    # Outside dev every entry must be confirmed (ADR-0012).
    path: Path | None = None


class CqlSettings(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    # CQL engine base URL; defaults to the FHIR base (HAPI clinical reasoning).
    base_url: HttpUrl | None = None
    # Hard cap on one $evaluate-measure call (AGENTS.md rule 14).
    timeout_s: float = Field(default=60.0, gt=0, le=300)
    # Approved measure registry (JSON). Defaults to the packaged registry.
    registry_path: Path | None = None


class DbSettings(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    # Runtime connection as the app role: INSERT and SELECT on audit tables only.
    url: SecretStr | None = None
    # Migration connection as the schema owner. Used only by `scintilla.audit.migrate`.
    migration_url: SecretStr | None = None
    app_role: str = Field(default="scintilla_app", pattern=r"^[a-z_][a-z0-9_]{0,62}$")
    pool_min: int = Field(default=1, ge=1, le=50)
    pool_max: int = Field(default=10, ge=1, le=100)
    command_timeout_s: float = Field(default=5.0, gt=0, le=60)


class RedisSettings(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    # Shared rate-limit counters only; Redis never holds anything patient-related.
    url: SecretStr | None = None
    socket_timeout_s: float = Field(default=1.0, gt=0, le=10)


class LimitSettings(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    requests_per_second: float = Field(default=5.0, gt=0, le=1000)
    burst: int = Field(default=20, ge=1, le=10_000)
    max_response_bytes: int = Field(default=500_000, ge=1_000, le=10_000_000)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="SCINTILLA_",
        env_nested_delimiter="__",
        extra="forbid",
        frozen=True,
    )

    env: Environment = Environment.DEV
    public_url: HttpUrl = HttpUrl("http://127.0.0.1:8000/mcp")
    host: str = "127.0.0.1"
    # Extra Host header values accepted besides public_url's host (DNS-rebinding guard).
    allowed_hosts: list[str] = Field(default_factory=list)
    # Browser origins accepted besides same-origin. Empty means none.
    allowed_origins: list[str] = Field(default_factory=list)
    port: int = Field(default=8000, ge=1, le=65535)
    enable_dev_cql: bool = False

    auth: AuthSettings = Field(default_factory=AuthSettings)
    fhir: FhirSettings = Field(default_factory=FhirSettings)
    deid: DeidSettings = Field(default_factory=DeidSettings)
    cql: CqlSettings = Field(default_factory=CqlSettings)
    profile: ProfileSettings = Field(default_factory=ProfileSettings)
    consent: ConsentSettings = Field(default_factory=ConsentSettings)
    db: DbSettings = Field(default_factory=DbSettings)
    redis: RedisSettings = Field(default_factory=RedisSettings)
    limits: LimitSettings = Field(default_factory=LimitSettings)

    @model_validator(mode="after")
    def _check_safety(self) -> Self:
        if self.auth.algorithm not in ALLOWED_JWT_ALGORITHMS:
            raise ValueError("auth.algorithm is not in the asymmetric allowlist")
        _require_real_secret("deid.hmac_key", self.deid.hmac_key, min_len=32)

        if self.env is Environment.DEV:
            return self

        # Non-dev: every rule below is a startup failure, not a warning.
        problems: list[str] = []
        if self.auth.dev_static_token is not None:
            problems.append("auth.dev_static_token is only allowed when env=dev")
        if self.enable_dev_cql:
            problems.append("enable_dev_cql is only allowed when env=dev")
        if not self.auth.issuer or self.auth.jwks_uri is None:
            problems.append("auth.issuer and auth.jwks_uri are required")
        elif self.auth.jwks_uri.scheme != "https":
            problems.append("auth.jwks_uri must use https")
        if self.cql.base_url is not None and self.cql.base_url.scheme != "https":
            problems.append("cql.base_url must use https")
        if self.fhir.base_url.scheme != "https":
            problems.append("fhir.base_url must use https")
        if self.public_url.scheme != "https":
            problems.append("public_url must use https")
        if self.fhir.auth_mode == "none":
            problems.append(
                "fhir service credentials are required "
                "(auth_mode=client_credentials or private_key_jwt)"
            )
        elif self.fhir.token_url is not None and self.fhir.token_url.scheme != "https":
            problems.append("fhir.token_url must use https")
        if self.db.url is None:
            problems.append("db.url is required (durable audit trail)")
        if self.redis.url is None:
            problems.append("redis.url is required (shared rate limits)")
        if problems:
            # Messages name settings only, never their values.
            raise ValueError("unsafe configuration: " + "; ".join(problems))
        return self

    @property
    def host_allowlist(self) -> list[str]:
        public = urlsplit(str(self.public_url))
        hosts = [public.netloc, public.hostname or ""]
        return sorted({h for h in [*hosts, *self.allowed_hosts] if h})

    @property
    def fhir_origin(self) -> tuple[str, str, int]:
        return url_origin(str(self.fhir.base_url))


def _require_real_secret(name: str, value: SecretStr | None, *, min_len: int) -> None:
    if value is None:
        raise ValueError(f"{name} is required")
    raw = value.get_secret_value()
    if len(raw) < min_len:
        raise ValueError(f"{name} must be at least {min_len} characters")
    lowered = raw.lower()
    if any(marker in lowered for marker in _PLACEHOLDER_MARKERS):
        raise ValueError(f"{name} looks like a placeholder")


def url_origin(url: str) -> tuple[str, str, int]:
    parts = urlsplit(url)
    scheme = parts.scheme.lower()
    port = parts.port or (443 if scheme == "https" else 80)
    return scheme, (parts.hostname or "").lower(), port
