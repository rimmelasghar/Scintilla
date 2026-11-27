# ADR-0005: Approved-registry-only CQL execution in production

Status: Accepted · Date: 2026-11-27

## Context
CQL runs on the engine and can be expensive or over-broad. CQL written by a model is effectively arbitrary code over the whole clinical record.

## Decision
Only libraries in the approved registry can run. Each entry records an ID, version, content hash and reviewer. A dev-only free-expression tool may exist behind `SCINTILLA_ENABLE_DEV_CQL`, and settings validation refuses that flag outside `ENV=dev`.

## Consequences
- The registry (`cql/registry.py`) is validated at startup. A malformed entry or a duplicate id stops the server.
- Before each evaluation, `CqlEngine` fetches the Library by canonical URL and version and compares the SHA-256 of its `text/cql` content with the registry. If they don't match, the call fails with `measure_integrity` and nothing is evaluated.
- Only `reportType=population` is requested. The output is counts and a score with small-cell suppression, never patient lists.
- No free-expression CQL tool exists. `SCINTILLA_ENABLE_DEV_CQL` stays reserved, and startup refuses it outside dev.
- The FHIR client allows only the `Measure/$evaluate-measure` operation, and it caps CQL execution time with `SCINTILLA_CQL__TIMEOUT_S` (at most 300 s).
