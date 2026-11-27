# ADR-0005: Approved-registry-only CQL execution in production

Status: Accepted · Date: 2026-11-27

## Context
CQL runs on the engine and can be expensive or over-broad. CQL written by a model is effectively arbitrary code over the whole clinical record.

## Decision
Only libraries in the approved registry can run. Each entry records an ID, version, content hash and reviewer. A dev-only free-expression tool may exist behind `SCINTILLA_ENABLE_DEV_CQL`, and settings validation refuses that flag outside `ENV=dev`.

## Consequences
The registry and the CQL adapter arrive in a later slice. The startup check is already in place, so the flag can't be misused later.
