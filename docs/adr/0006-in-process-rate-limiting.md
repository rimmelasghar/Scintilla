# ADR-0006: In-process rate limiting until a Redis-backed limiter

Status: Superseded by ADR-0008 · Date: 2026-11-27

## Context
ARCHITECTURE.md §4.3 requires horizontal scaling, with shared counters in Redis. FastMCP 4.2.6's `RateLimitingMiddleware` keeps its token buckets in process memory.

## Decision
v0.1 uses FastMCP's `RateLimitingMiddleware`, keyed by the verified principal's subject and configured with `SCINTILLA_LIMITS__REQUESTS_PER_SECOND` and `SCINTILLA_LIMITS__BURST`. Rate-limited calls are audited as denials.

## Consequences
- With N replicas, the effective limit is N times the configured one. That is acceptable for a single-replica dev setup, not for production.
- Replace it with a Redis-backed limiter before any multi-replica deployment. That needs a new dependency, which needs approval.
