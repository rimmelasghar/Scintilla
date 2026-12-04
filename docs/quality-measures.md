# Validating a quality measure

*For the clinicians and epidemiologists who approve indicators, and the engineers who prepare them.* You don't need to read CQL. You review a table of synthetic patients and what the indicator should say about each one.

## The rule

An indicator runs in production only when its registry entry says `validated` and names at least two reviewers (ADR-0013). Until then it's a `draft`, available only on the development stack.

## Steps

1. **Engineer: prepare.**
   - Write the CQL in `deploy/docker/seed/measures/`.
   - Package it with `uv run python scripts/build_measure.py …`.
   - Add a `draft` registry entry with the printed hash.
2. **Engineer: build the cohort.** Write `deploy/docker/seed/validation/<id>.json` together with the synthetic FHIR data. Include typical cases and every boundary in the definition: the exact time limit, the age threshold, excluded admission types, dates outside the period, wrong procedure codes.
3. **Reviewers: check the cohort.** For each row, read `why` and the expected `initial-population`, `denominator` and `numerator`, and confirm they match the indicator definition (for example the current PNE protocol). Ask for missing cases.
4. **Engineer: run the harness** on the development stack:
   ```bash
   docker compose -f deploy/docker/compose.dev.yml up -d --build
   uv run python -m scintilla.cql.validate <measure-id>
   ```
   Every case must say PASS. A mismatch means the logic and the agreed definition differ. Fix one of them, and get the reviewers' agreement if the definition changes.
5. **Reviewers: sign off.** Record the outcome in a validation report (your template). Then set the registry entry:
   ```json
   "status": "validated",
   "validation": {
     "reviewers": ["Dr …", "Dr …"],
     "validated_on": "2026-…",
     "evidence": "Validation report VR-…",
     "cohort": "deploy/docker/seed/validation/<id>.json"
   }
   ```
6. **Any later change** to the CQL changes its hash and needs steps 3–5 again.

## Current drafts

| Measure | Cohort result | Known gaps for review |
|---|---|---|
| `hip-fracture-surgery-2-days`: patients 65+ with femoral neck fracture operated within 48 h | 8/8 cases pass | Patient-based (PNE counts admissions); PNE exclusions not applied; confirm the procedure code list |
| `lap-cholecystectomy-los-3-days`: laparoscopic cholecystectomy with post-operative stay under 3 days | 6/6 cases pass | Patient-based; PNE exclusions not applied; "ordinary admission" approximated by encounter class |
| `diabetes-hba1c-testing`: type 2 diabetics with an HbA1c test in the period | 14/14 cases pass | Dev sample, not a PNE indicator |

Counts between 1 and k−1 (default k = 10) are always suppressed in tool output, whatever the measure.
