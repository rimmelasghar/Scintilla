# ADR-0002: Resource server only; no token passthrough

Status: Accepted · Date: 2026-11-27

## Context
MCP clients present OAuth bearer tokens. Forwarding them to the FHIR server would let FHIR authorise on the client's behalf. That creates the confused-deputy problem and removes Scintilla's policy as the control point.

## Decision
Scintilla validates tokens and never issues or forwards them. Validation covers the JWKS signature, `iss`, `aud` (must equal `SCINTILLA_PUBLIC_URL`), expiry and the required scope, with asymmetric algorithms only. Outbound FHIR calls use Scintilla's own service credentials. Roles, purposes and the practitioner id come only from verified claims.

## Consequences
- Service credentials use the OAuth 2.0 client credentials grant with HTTP Basic client authentication (`fhir/auth.py`). Tokens are cached until 30 s before expiry and refreshed once on a 401. Outside dev, `FHIR__AUTH_MODE=client_credentials` and an https `FHIR__TOKEN_URL` are required. SMART Backend Services (`private_key_jwt`) can be added later.
- A test checks that no outbound FHIR request carries an `Authorization` header or the client token.
- Dev static-token mode is refused outside `ENV=dev` in two places: the settings validator and `build_verifier`.
