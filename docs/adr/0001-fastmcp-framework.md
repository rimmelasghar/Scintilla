# ADR-0001: FastMCP 4.x as the MCP framework

Status: Accepted · Date: 2026-11-27

## Context
Scintilla needs an MCP server with token verification, a middleware pipeline, Streamable HTTP and an in-memory client for tests. Building this on the raw MCP SDK would mean re-implementing security-critical plumbing.

## Decision
Use FastMCP, pinned to an exact version (`fastmcp==4.2.6`) in `pyproject.toml` and `uv.lock`. Every FastMCP API is checked against the pinned version's source or docs before use.

Two built-ins are deliberately not used:
- `ErrorHandlingMiddleware` copies `str(error)` into client messages and logs. Pydantic errors include argument values, so Scintilla uses its own `ErrorMaskingMiddleware`.
- `@mcp.tool` on plain functions. Tools are `GovernedTool` subclasses built from a `ToolSpec`. That way registration can enforce AGENTS.md rule 17, and a tool can refuse to run without an allow decision.

## Consequences
- FastMCP upgrades are deliberate PRs. Each one re-checks the APIs above and the logging behaviour. FastMCP logs tool exceptions with tracebacks, so tool errors must carry reason codes only.
- Tests use FastMCP's in-memory client. They simulate authentication by setting the SDK's `auth_context_var`, which is where FastMCP's HTTP auth middleware puts verified tokens.
