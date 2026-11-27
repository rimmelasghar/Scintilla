"""Token verifier construction.

Scintilla is an OAuth 2.1 resource server only (ADR-0002). It validates tokens
issued by the customer's IdP and never forwards them anywhere.
"""

from __future__ import annotations

from fastmcp.server.auth.auth import TokenVerifier
from fastmcp.server.auth.providers.jwt import JWTVerifier, StaticTokenVerifier

from scintilla.config import ALLOWED_JWT_ALGORITHMS, Environment, Settings


class UnsafeAuthConfigError(RuntimeError):
    pass


def build_verifier(settings: Settings) -> TokenVerifier:
    auth = settings.auth

    if auth.dev_static_token is not None:
        # Second check on top of the Settings validator: dev static tokens can
        # never be enabled outside dev, even if Settings is built another way.
        if settings.env is not Environment.DEV:
            raise UnsafeAuthConfigError("dev static token mode is refused outside env=dev")
        claims: dict[str, object] = {
            "client_id": "dev-client",
            "scopes": [auth.required_scope, "scintilla.aggregate"],
            "sub": "dev-user",
            # IdP-side names; they grant nothing unless ROLE_MAPPING maps them.
            auth.roles_claim: ["dev-clinician", "dev-quality"],
            auth.purpose_claim: ["TREAT", "QUALITY"],
        }
        if auth.dev_practitioner_id is not None:
            claims[auth.practitioner_claim] = auth.dev_practitioner_id
        return StaticTokenVerifier(
            tokens={auth.dev_static_token.get_secret_value(): claims},
            required_scopes=[auth.required_scope],
        )

    if not auth.issuer or auth.jwks_uri is None:
        raise UnsafeAuthConfigError("auth.issuer and auth.jwks_uri are required")
    if auth.algorithm not in ALLOWED_JWT_ALGORITHMS:
        raise UnsafeAuthConfigError("auth.algorithm is not allowed")

    return JWTVerifier(
        jwks_uri=str(auth.jwks_uri),
        issuer=auth.issuer,
        # Audience = Scintilla's canonical URI. Tokens minted for any other
        # resource are rejected (no confused deputy).
        audience=str(settings.public_url),
        algorithm=auth.algorithm,
        required_scopes=[auth.required_scope],
    )
