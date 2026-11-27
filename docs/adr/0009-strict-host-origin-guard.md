# ADR-0009: Strict Host/Origin validation on the HTTP transport

Status: Accepted · Date: 2026-11-27

## Context
ARCHITECTURE.md §4.3 requires DNS-rebinding protection. FastMCP 4.2.6's `run(transport="http")` defaults `host_origin_protection` to `False`, which turns its Host/Origin guard off and also disables the MCP SDK's own guard.

## Decision
`python -m scintilla` always runs with `host_origin_protection=True` (strict mode):
- The Host allowlist is the host of `SCINTILLA_PUBLIC_URL` plus `SCINTILLA_ALLOWED_HOSTS`.
- Browser origins other than same-origin are rejected unless they're listed in `SCINTILLA_ALLOWED_ORIGINS`.

## Consequences
- A request with a foreign `Host` header gets `421`, and a foreign `Origin` gets `403`. Security tests cover both.
- A reverse proxy must forward a `Host` that's in the allowlist, normally the public hostname.
