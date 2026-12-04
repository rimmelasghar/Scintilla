"""SMART Backend Services client authentication (private_key_jwt), ADR-0011.

Scintilla signs a short-lived JWT client assertion with its own private key
(RS384 or ES384, as SMART requires) instead of sending a shared secret. The FHIR
authorization server verifies it with the public key registered for Scintilla;
`python -m scintilla.fhir.jwks` prints that public JWKS.
"""

from __future__ import annotations

import json
import sys
import time
import uuid
from typing import Any

import jwt
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from cryptography.hazmat.primitives.serialization import load_pem_private_key
from jwt.algorithms import ECAlgorithm, RSAAlgorithm
from pydantic import SecretStr, ValidationError

ASSERTION_TYPE = "urn:ietf:params:oauth:client-assertion-type:jwt-bearer"
SMART_ALGORITHMS = frozenset({"RS384", "ES384"})
# SMART caps the assertion lifetime at 5 minutes; use less.
_ASSERTION_LIFETIME_S = 240

PrivateKey = rsa.RSAPrivateKey | ec.EllipticCurvePrivateKey


class KeyError_(ValueError):
    """The configured private key can't be used. Never carries key material."""


def load_private_key(pem: SecretStr, algorithm: str) -> PrivateKey:
    if algorithm not in SMART_ALGORITHMS:
        raise KeyError_("algorithm must be RS384 or ES384")
    try:
        key = load_pem_private_key(pem.get_secret_value().encode(), password=None)
    except (ValueError, TypeError):
        raise KeyError_("private key is not a valid unencrypted PEM key") from None
    if algorithm == "RS384":
        if not isinstance(key, rsa.RSAPrivateKey) or key.key_size < 2048:
            raise KeyError_("RS384 needs an RSA key of at least 2048 bits")
    elif not isinstance(key, ec.EllipticCurvePrivateKey) or not isinstance(key.curve, ec.SECP384R1):
        raise KeyError_("ES384 needs a P-384 EC key")
    return key


def client_assertion(
    *, key: PrivateKey, algorithm: str, key_id: str, client_id: str, token_url: str
) -> str:
    now = int(time.time())
    claims = {
        "iss": client_id,
        "sub": client_id,
        "aud": token_url,
        "iat": now,
        "exp": now + _ASSERTION_LIFETIME_S,
        "jti": uuid.uuid4().hex,
    }
    return jwt.encode(claims, key, algorithm=algorithm, headers={"kid": key_id, "typ": "JWT"})


def public_jwks(key: PrivateKey, algorithm: str, key_id: str) -> dict[str, Any]:
    public = key.public_key()
    jwk_json = (
        RSAAlgorithm.to_jwk(public)
        if isinstance(public, rsa.RSAPublicKey)
        else ECAlgorithm.to_jwk(public)
    )
    jwk: dict[str, Any] = json.loads(jwk_json)
    jwk.update({"kid": key_id, "alg": algorithm, "use": "sig", "key_ops": ["verify"]})
    return {"keys": [jwk]}


def main() -> int:
    """Print the public JWKS to register with the FHIR authorization server."""
    from scintilla.config import Settings

    try:
        fhir = Settings().fhir
    except ValidationError:
        print("invalid settings", file=sys.stderr)
        return 2
    if fhir.private_key is None or fhir.key_id is None:
        print("fhir.private_key and fhir.key_id are required", file=sys.stderr)
        return 2
    key = load_private_key(fhir.private_key, fhir.signing_algorithm)
    print(json.dumps(public_jwks(key, fhir.signing_algorithm, fhir.key_id), indent=2))
    return 0
