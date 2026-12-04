# ADR-0012: Regional HL7 Italia / FSE profiles, confirmed before go-live

Status: Accepted · Date: 2026-12-04

## Context
Regional FSE 2.0 and hospital FHIR servers don't all use the same identifier and coding-system URIs. A codice fiscale, an ICD-9-CM diagnosis from the SDO, or an AIC medicinal code may arrive under an HL7 Italia URI, a national OID or a regional variant. If Scintilla expects the wrong URI, patient lookup silently finds nobody and coded data silently disappears from results. Neither failure is visible to the user, and both are unsafe for care.

## Decision
- Identifier and coding-system URIs move out of code into a **regional profile** (JSON): `identifiers.codice_fiscale` and `code_systems.<system>` lists (aliases allowed).
- Every entry is `confirmed` or `to_confirm`. The packaged `hl7-italia-base` profile marks international standards (LOINC, SNOMED CT, the HL7 ICD-9-CM/ICD-10 URIs, ATC, ActCode) `confirmed`. It marks the codice fiscale URI and the AIC OID `to_confirm`, because they must be checked against each region's server.
- A regional profile `extends` the base, adds or overrides entries, and records who confirmed it (`confirmed_by`).
- **Outside `ENV=dev`, Scintilla refuses to start while any entry is `to_confirm`.**
- `python -m scintilla.profiles.probe` samples a region's **test** server with Scintilla's service credentials. It reports which identifier and coding-system URIs occur (counts only, never values) and the shapes of the `Consent` resources. The region's FSE team reviews that report to confirm the entries.
- One URI can't map to two code systems: the profile is rejected.

## Consequences
- Go-live in a region requires that region's sign-off, recorded in its profile. That's intended: it can't be skipped by configuration.
- Adding a region is a data change (a profile JSON in a ConfigMap), not a code change.
- Consent category and purpose codes stay in `SCINTILLA_CONSENT__*` (ADR-0010). The probe reports consent shapes so they can be set correctly.
- The AIC OID in the base profile is a best-known value, not verified against a live regional server. That is exactly what the `to_confirm` status expresses.
