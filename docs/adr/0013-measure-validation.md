# ADR-0013: Clinical validation gate for quality measures

Status: Accepted · Date: 2026-12-04

## Context
A quality indicator that is computed wrongly but looks authoritative is worse than no indicator: it can misdirect clinical governance and staff. Engineering can implement an indicator's logic, but only clinicians and epidemiologists can say it matches the intended definition, such as the AGENAS Programma Nazionale Esiti (PNE) protocol. CQL is hard for them to review directly.

## Decision
- Each registry entry has a `status`:
  - `draft`: runs only in `ENV=dev`
  - `validated`: the only status that runs in production
  - `retired`: never runs
- `validated` requires a `validation` record: at least two named reviewers, the date, an evidence reference, and the cohort spec that passed. Registry loading rejects a `validated` entry without one.
- **Validation is by cohort, not by reading CQL.** Each measure has a synthetic cohort spec (`deploy/docker/seed/validation/<id>.json`). It lists one row per patient: the expected membership of each population, and a plain-language reason. Reviewers check the reasons and expectations against the indicator definition, including boundary cases.
- `python -m scintilla.cql.validate` evaluates every cohort patient individually (patient-level `$evaluate-measure`) and fails on any mismatch. It runs only in dev against the local stack, because patient-level results never leave Scintilla through an MCP tool. CI runs it on every change.
- `scripts/build_measure.py` packages a measure's CQL into Library and Measure resources and prints the hash for the registry.

## Consequences
- Two PNE-style drafts ship (hip fracture surgery within 2 days, laparoscopic cholecystectomy stay under 3 days) next to the diabetes dev sample. All three pass their cohorts and **all three remain `draft`** until clinicians review them. Their CQL lists the known differences from PNE (patient-based rather than admission-based, exclusions not yet applied).
- Changing a measure's CQL changes its hash. The harness must pass again and the reviewers must re-confirm before the entry can be `validated` again.
- CQL in this registry retrieves into named definitions and filters in memory, because HAPI fails when it pushes `where` clauses and date filters into FHIR search. The validation harness catches such engine issues.
