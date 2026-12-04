# Tool reference

Every tool is read-only, authorized by the policy engine and audited. Patient-scoped tools also apply the patient's FSE choices (ADR-0010): an opposition to the purpose denies the call with `consent_denied`, and obscured records, codes or confidentiality labels are removed from results without any marker. Each tool's contract is its `ToolSpec` in `src/scintilla/tools/`, and registration fails when any declaration is missing.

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

## `find_patient`

**Purpose:** exact lookup of one patient by codice fiscale, which returns their FHIR id.

| | |
|---|---|
| Scope | `scintilla.read` |
| Purposes | `TREAT` only (clinician) |
| Patient-scoped | no at policy time; the handler returns a match only when the caller is in an active `CareTeam` of the matched patient |

**Inputs:** `identifier_value` (codice fiscale, format-checked, case-insensitive), `identifier_type` (`CODICE_FISCALE`), `purpose_of_use`.

**Output:** `matched`, `patient_id`, `provenance`. "No match" covers four cases, which are deliberately indistinguishable:
- no patient has the code
- more than one patient has it
- the caller has no care relationship with the patient
- the caller's token has no practitioner claim

**Audit:** the codice fiscale is stored only as a keyed pseudonym.

**Deliberately not returned:** names, demographics, the identifier itself, fuzzy or partial matches.

## `get_patient_summary`

**Purpose:** a compact clinical picture of one patient.

Scope, purposes and the patient-scope rule are the same as `get_lab_history`.

**Output:**
- `gender`
- `birth` (full date at `IDENTIFIED`, year only otherwise)
- `deceased`
- up to 20 each of `active_conditions`, `allergies` and `active_medications`, as codes with Italian/English labels
- `provenance`

**Deliberately not returned:** name, address, telecom, identifiers, narrative, notes, reaction descriptions.

## `get_conditions`

**Purpose:** the patient's problem list.

Scope, purposes and the patient-scope rule are the same as `get_lab_history`.

**Inputs:**
- `patient_id`
- `status`: `active` (default), `resolved` or `all`
- `limit`: 1–200, default 50
- `purpose_of_use`

**Output:** `conditions[]`, each with:
- `id`
- `code` (ICD-9-CM, ICD-10 or SNOMED CT, with labels)
- `clinical_status`
- `onset` / `abatement` (year-month below `IDENTIFIED`)

**Deliberately not returned:** `code.text`, `display`, notes, evidence, asserter, encounter. Conditions coded only as free text are dropped.

## `get_medications`

**Purpose:** the patient's medications, newest first. Covers prescriptions (`MedicationRequest`) and medication statements (`MedicationStatement`).

Scope, purposes and the patient-scope rule are the same as `get_lab_history`.

**Inputs:**
- `patient_id`
- `status`: `active` (default) or `all`
- `limit`: 1–200
- `purpose_of_use`

**Output:** `medications[]`, each with:
- `id`
- `source`: `prescription` or `statement`
- `medication`: ATC, RxNorm or SNOMED CT, with labels. Read from the inline `medicationCodeableConcept`, or from a contained or `_include`d `Medication` (its `code` only).
- `status`
- `date`: date authored for prescriptions, effective date for statements

**Deliberately not returned:** dosage text, notes, requester, pharmacy, reasons, free-text names, `Medication` narrative or text. A reference to a `Medication` the server didn't return is dropped, never guessed. A `Medication` the patient obscured hides every entry that points to it.

## `get_encounters`

**Purpose:** the patient's encounter timeline.

Scope, purposes and the patient-scope rule are the same as `get_lab_history`.

**Inputs:**
- `patient_id`
- `since` / `until`: bounded like `get_lab_history`
- `limit`: 1–200
- `purpose_of_use`

**Output:** `encounters[]`, each with:
- `id`
- `encounter_class` (v3 ActCode, with labels)
- `type` (SNOMED CT, with labels)
- `status`
- `start` / `end`

**Deliberately not returned:** reason text, diagnoses, participants, locations, service provider, discharge details.

## `list_quality_measures`

**Purpose:** lists the measures approved to run on this server.

| | |
|---|---|
| Scope | `scintilla.aggregate` (and the base `scintilla.read`) |
| Purposes | `QUALITY`, `RESEARCH`, `TREAT`; output is always `AGGREGATE_ONLY` |
| Patient-scoped | no |

**Output:** `measures[]`, each with `id`, `version`, `title_it`, `title_en` and `description`. The tool makes no FHIR calls.

**Deliberately not returned:** CQL source, measure logic, patient data.

## `evaluate_quality_measure`

**Purpose:** computes one approved measure for a period, using the CQL engine's `$evaluate-measure` with `reportType=population`.

**Inputs:**
- `measure_id`: must be in the registry
- `period_start` / `period_end`: 2000-01-01 or later, at most 3 years apart, not in the future
- `organization_id`: optional; passed as `subject=Organization/{id}` if the engine supports it
- `purpose_of_use`

**Before it evaluates:**
- an unknown `measure_id` fails with `unknown_measure`, and no engine call is made
- the engine's `Library` must hash to the registry's `library_sha256`; otherwise the call fails with `measure_integrity` and nothing is evaluated

**Output:**
- `populations[]`: FHIR population code, count and `suppressed` flag
- `score`, `score_suppressed`
- `small_cell_threshold`
- `provenance`

Counts between 1 and k−1 are suppressed (k is `SCINTILLA_DEID__SMALL_CELL_THRESHOLD`, default 10), and so is any score derived from a suppressed count. Zero counts are shown.

**Deliberately not returned:** patient lists, `evaluatedResource`, subject-level reports, contained resources, narrative. The tool can't run arbitrary CQL.

### Measure registry

`src/scintilla/cql/approved_measures.json` (or `SCINTILLA_CQL__REGISTRY_PATH`) lists the approved measures. Each entry has:
- `id`, `version`
- `measure_url`
- `library_url`, `library_version`
- `library_sha256`: hash of the CQL source bytes
- `reviewer`, `approved_on`

The packaged entry `diabetes-hba1c-testing` is a **dev sample that has not been clinically validated**. Its Library and Measure live in `deploy/docker/seed/measures/`.
