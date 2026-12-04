library ScintillaHipFractureSurgery2Days version '0.1.0'

// DRAFT, not clinically validated. PNE-style indicator (AGENAS Programma
// Nazionale Esiti): patients aged 65 or over admitted with a femoral neck
// fracture (ICD-9-CM 820.x) who had hip surgery within 48 hours of admission.
//
// Known differences from the PNE protocol, for clinical review:
// - patient-based (one admission per patient), whereas PNE counts admissions;
// - no PNE exclusions (e.g. transfers, polytrauma, metastatic disease);
// - procedure list follows the PNE definition as understood; confirm it.
//
// Dates are compared in memory, not pushed into FHIR search (HAPI limitation).

using FHIR version '4.0.1'

parameter "Measurement Period" Interval<DateTime>

context Patient

define "ICD9CM": 'http://hl7.org/fhir/sid/icd-9-cm'

define "Hip Surgery Codes":
  { '79.00', '79.05', '79.10', '79.15', '79.20', '79.25', '79.30', '79.35',
    '79.40', '79.45', '79.50', '79.55', '79.60', '79.65', '79.85', '79.95',
    '81.40', '81.51', '81.52' }

// Retrieve into named definitions, then filter in memory: HAPI fails when it
// tries to push these where-clauses into FHIR search parameters.
define "Encounters": [Encounter]
define "Conditions": [Condition]
define "Procedures": [Procedure]

define "Inpatient Admissions":
  "Encounters" E
    where E.class.code.value in { 'IMP', 'ACUTE' }
      and E.period.start.value in "Measurement Period"

define "Hip Fracture Admissions":
  "Inpatient Admissions" E
    where years between Patient.birthDate.value and date from E.period.start.value >= 65
      and exists (
        "Conditions" C
          where C.encounter.reference.value = 'Encounter/' + E.id.value
            and exists (
              C.code.coding X
                where X.system.value = "ICD9CM" and StartsWith(X.code.value, '820')
            )
      )

define "Initial Population":
  exists "Hip Fracture Admissions"

define "Denominator":
  "Initial Population"

define "Numerator":
  exists (
    "Hip Fracture Admissions" E
      where exists (
        "Procedures" P
          where P.encounter.reference.value = 'Encounter/' + E.id.value
            and exists (
              P.code.coding X
                where X.system.value = "ICD9CM" and X.code.value in "Hip Surgery Codes"
            )
            and hours between E.period.start.value and (P.performed as FHIR.dateTime).value <= 48
      )
  )
