# ADR-0010: FSE 2.0 consent semantics on FHIR Consent

Status: Accepted · Date: 2026-12-04

## Context
v0.1 treated any active `Consent` with a top-level `deny` as a block on every purpose. That is too coarse for the FSE 2.0, where patients can:
- oppose consultation of their record, entirely or for specific purposes
- obscure (*oscuramento*) single documents or categories of data, so that professionals can't see them and can't tell that anything is hidden
- in regions that require it, give an explicit consent before professionals may consult the record

HL7 Italia profiles for these choices vary by region, so Scintilla maps them onto core FHIR R4 `Consent` elements and makes the region-specific parts configurable.

## Decision
`policy/consent.py` evaluates every active `Consent` of the patient whose `provision.period` covers today:

| FSE choice | FHIR shape | Effect |
|---|---|---|
| Opposition | top-level `provision.type = deny`, optional `provision.purpose` (v3 ActReason) | Denies the matching purposes (`TREAT`/`ETREAT`/`CAREMGT`, `HQUALIMP`/`HOPERAT`, `HRESCH`/`CLINTRCH`), or every purpose if none is listed. Reason `consent_denied`. |
| Oscuramento | nested `deny` provisions (under a `permit`) with `data.reference`, `code` or `securityLabel` | Matching resources are dropped from tool results before projection, with no marker, gap or changed flag. |
| Explicit consultation consent | `provision.type = permit` with `category` = configured code | When `SCINTILLA_CONSENT__MODE=opt_in`, `TREAT` access requires it. |

Fail-closed rules:
- A nested `deny` that names nothing to obscure counts as an opposition.
- An unparseable period raises an error, which the policy engine turns into a deny (`policy_error`).
- More active consents than `SCINTILLA_CONSENT__MAX_CONSENTS` is also a deny.

The obscured items travel in the policy `Decision`. Tools receive them as a `deid.obscuring.Obscured` value and filter with `visible()`, so `tools` still never import `policy`.

## Consequences
- Settings: `SCINTILLA_CONSENT__MODE` (`opt_out` by default), `__CONSULTATION_SYSTEM` and `__CONSULTATION_CODE` (default LOINC `59284-0`, "Patient consent"), `__MAX_CONSENTS`. Each region must confirm the category code its FSE uses.
- Quality measures run on the CQL engine over the whole population, so oscuramento and research opposition can't be applied per patient there. Small-cell suppression still applies. A per-patient exclusion inside the measure logic is future work.
- `find_patient` doesn't evaluate consent. It only reveals an id to a caller who is in the patient's care team, and every follow-up call is consent-checked.
