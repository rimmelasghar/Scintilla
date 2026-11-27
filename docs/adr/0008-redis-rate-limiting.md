# ADR-0008: Redis-backed rate limiting

Status: Accepted · Date: 2026-11-27 · Supersedes ADR-0006

## Context
FastMCP's `RateLimitingMiddleware` counts in process memory, so with N replicas the real limit is N times the configured one. Scintilla must scale horizontally (ARCHITECTURE.md §4.3).

## Decision
- `RedisRateLimitMiddleware` runs a token bucket per principal as one Lua script. The script reads Redis's own `TIME`, so replica clock skew doesn't matter and the check is atomic.
- Bucket keys are `scintilla:rl:<hmac>`. The HMAC key is derived from the de-identification key, so someone reading Redis can't link a key to a subject. Redis holds only `tokens` and `ts`, with a TTL.
- **Fail closed:** if Redis errors or times out, the call is denied with `limiter_unavailable` and audited as a denial.
- `SCINTILLA_REDIS__URL` is required outside `dev`. In `dev` without Redis, FastMCP's in-process limiter stays in the same middleware slot.

## Consequences
- A Redis outage stops all tool calls. That's deliberate, and `/readyz` reports it.
- New dependency: `redis` (redis-py, MIT), approved by the maintainer.
