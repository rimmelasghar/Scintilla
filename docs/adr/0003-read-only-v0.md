# ADR-0003: Read-only tool surface for v0.x

Status: Accepted · Date: 2026-11-27

## Context
Prompt injection through clinical free text is a realistic threat. A write-capable tool would turn a data-disclosure risk into a patient-safety risk.

## Decision
All v0.x tools are read-only. `ToolSpec` registration fails unless `readOnlyHint=True`, `destructiveHint` is unset or false, and both `idempotentHint` and `openWorldHint` are declared. The FHIR client only issues GET requests.

## Consequences
Any write capability needs a new ADR, a distinct scope, a human-confirmation pattern and the maintainer's explicit approval.
