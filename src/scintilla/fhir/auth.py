"""Scintilla's own service credentials for the FHIR server (ADR-0002).

OAuth 2.0 client credentials grant. Client authentication is either HTTP Basic
with a shared secret, or SMART Backend Services: a signed JWT client assertion
(private_key_jwt, ADR-0011). The token endpoint comes from config only. The
client's bearer token is never involved: this is the only credential Scintilla
ever sends upstream.
"""

from __future__ import annotations

import asyncio
import logging
import time

import httpx
from pydantic import SecretStr

from scintilla.config import FhirSettings
from scintilla.errors import UpstreamError
from scintilla.fhir.smart import ASSERTION_TYPE, PrivateKey, client_assertion, load_private_key

logger = logging.getLogger(__name__)

_EXPIRY_MARGIN_S = 30
_MAX_TOKEN_LIFETIME_S = 3600
_MAX_TOKEN_RESPONSE_BYTES = 64_000


class ServiceTokenProvider:
    def __init__(
        self,
        settings: FhirSettings,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        if settings.token_url is None or settings.client_id is None:
            raise ValueError("service credentials need token_url and client_id")
        self._token_url = str(settings.token_url)
        self._client_id = settings.client_id
        self._client_secret = settings.client_secret
        self._signing_key: PrivateKey | None = None
        if settings.auth_mode == "private_key_jwt":
            if settings.private_key is None or settings.key_id is None:
                raise ValueError("private_key_jwt needs private_key and key_id")
            self._signing_key = load_private_key(settings.private_key, settings.signing_algorithm)
        elif settings.client_secret is None:
            raise ValueError("client_credentials needs client_secret")
        self._scope = settings.scope
        self._settings = settings
        self._transport = transport
        self._client: httpx.AsyncClient | None = None
        self._token: SecretStr | None = None
        self._expires_at = 0.0
        self._lock = asyncio.Lock()

    def __repr__(self) -> str:
        return "ServiceTokenProvider(token=**********)"

    @property
    def _http(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                timeout=httpx.Timeout(
                    self._settings.read_timeout_s, connect=self._settings.connect_timeout_s
                ),
                follow_redirects=False,
                verify=True,
                transport=self._transport,
            )
        return self._client

    async def aclose(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    def invalidate(self) -> None:
        self._token = None
        self._expires_at = 0.0

    async def token(self) -> str:
        async with self._lock:
            if self._token is None or time.monotonic() >= self._expires_at:
                await self._refresh()
            assert self._token is not None  # noqa: S101 - set by _refresh or it raised
            return self._token.get_secret_value()

    async def _refresh(self) -> None:
        data = {"grant_type": "client_credentials"}
        if self._scope:
            data["scope"] = self._scope
        # Base httpx.Auth adds nothing: the assertion in the form is the credential.
        auth: httpx.Auth = httpx.Auth()
        if self._signing_key is not None:
            assert self._settings.key_id is not None  # noqa: S101 - checked in __init__
            data["client_assertion_type"] = ASSERTION_TYPE
            data["client_assertion"] = client_assertion(
                key=self._signing_key,
                algorithm=self._settings.signing_algorithm,
                key_id=self._settings.key_id,
                client_id=self._client_id,
                token_url=self._token_url,
            )
        else:
            assert self._client_secret is not None  # noqa: S101 - checked in __init__
            auth = httpx.BasicAuth(self._client_id, self._client_secret.get_secret_value())
        try:
            resp = await self._http.post(
                self._token_url,
                data=data,
                auth=auth,
                headers={"Accept": "application/json"},
            )
        except httpx.HTTPError as exc:
            logger.warning("service token request failed", extra={"error_type": type(exc).__name__})
            raise UpstreamError() from None
        if resp.status_code != 200 or len(resp.content) > _MAX_TOKEN_RESPONSE_BYTES:
            logger.warning("service token rejected", extra={"status": resp.status_code})
            raise UpstreamError()
        try:
            body = resp.json()
        except ValueError:
            raise UpstreamError() from None
        token = body.get("access_token") if isinstance(body, dict) else None
        token_type = body.get("token_type", "") if isinstance(body, dict) else ""
        expires_in = body.get("expires_in", 300) if isinstance(body, dict) else 300
        if (
            not isinstance(token, str)
            or not token
            or not isinstance(token_type, str)
            or token_type.lower() != "bearer"
            or not isinstance(expires_in, int)
            or expires_in <= _EXPIRY_MARGIN_S
        ):
            raise UpstreamError()
        lifetime = min(expires_in, _MAX_TOKEN_LIFETIME_S) - _EXPIRY_MARGIN_S
        self._token = SecretStr(token)
        self._expires_at = time.monotonic() + lifetime
