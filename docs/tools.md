# Tool reference

Every tool is read-only, authorized by the policy engine and audited. Each tool's contract is its `ToolSpec` in `src/scintilla/tools/`, and registration fails when any declaration is missing.

## `get_lab_history`

**Purpose:** laboratory results for one patient, filtered by LOINC code and date range, newest first.

| | |
|---|---|
| Scope | `scintilla.read` |
| Purposes | `TREAT` (clinician → `IDENTIFIED`), `RESEARCH` (researcher → `PSEUDONYMISED`) |
| Patient-scoped | yes: needs an active `CareTeam` membership for the caller's `fhir_practitioner` claim, and no active `Consent` with a `deny` provision |
| Annotations | `readOnlyHint`, `idempotentHint`, `openWorldHint: false` |

**Inputs**

| Field | Constraint |
|---|---|
| `patient_id` | FHIR id, `^[A-Za-z0-9\-.]{1,64}$` |
| `loinc_codes` | 1–10 unique codes, `^[0-9]{1,7}-[0-9]$` |
| `since` | date, 1900-01-01 to today |
| `until` | optional date, from `since` to tomorrow |
| `limit` | 1–200, default 50 |
| `purpose_of_use` | `TREAT` \| `QUALITY` \| `RESEARCH`; must be granted by the token |

**Output:** `patient` (id, or `v1:patient:…` pseudonym), plus `results[]` with these fields:
- `id` (pseudonymised below `IDENTIFIED`)
- `loinc`
- `label_it` / `label_en` (from Scintilla's table, not FHIR `display`)
- `value`
- `unit` (UCUM code only)
- `interpretation` (code only)
- `effective` (date, or year-month below `IDENTIFIED`)
- `status`

The output ends with a `provenance` block: source name, retrieval time, disclosure level, count and truncation flag.

**Deliberately not returned:**
- narrative (`text`) and `note`
- FHIR `display` strings
- free-text values or units
- performer, specimen and encounter
- any resource other than matching `Observation`s for the requested codes
