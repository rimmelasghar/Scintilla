# ADR-0011: SMART Backend Services (private_key_jwt) for FHIR service auth

Status: Accepted · Date: 2026-12-04

## Context
ADR-0002 gives Scintilla its own credentials for FHIR, implemented first with a client secret (HTTP Basic). Many regional FHIR platforms and the SMART App Launch "Backend Services" profile require asymmetric client authentication instead: a signed JWT client assertion, with no shared secret.

## Decision
- Add `SCINTILLA_FHIR__AUTH_MODE=private_key_jwt`.
- Scintilla signs a client assertion for each token request:
  - `iss` and `sub` are the client id, and `aud` is the token URL
  - lifetime of 240 s, under SMART's 5-minute maximum
  - a fresh `jti` each time, and the configured `kid` in the header
- Algorithms: `RS384` (RSA, at least 2048 bits) or `ES384` (P-384), as SMART requires. The key is loaded and checked at startup, and an unusable or mismatched key stops the server. Error messages never include key material.
- The private key arrives as a PEM in `SCINTILLA_FHIR__PRIVATE_KEY` (a `SecretStr`), injected from a secret manager.
- `python -m scintilla.fhir.jwks` prints the public JWKS (public parameters only) to register with the authorization server.
- Uses `pyjwt[crypto]` (MIT). It was already in the lockfile as a FastMCP dependency, and the maintainer approved declaring it directly.

## Consequences
- Outside dev, `client_credentials` and `private_key_jwt` both satisfy the service-credential requirement.
- Key rotation: generate a new key with a new `kid`, register the new JWKS with the authorization server, then switch the settings. The old `kid` can be removed once no token issued with it is still in use.
- Publishing a JWKS URL (`jku`) for the authorization server to fetch isn't implemented. The JWKS is registered out of band.
