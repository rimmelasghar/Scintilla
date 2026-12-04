library ScintillaLapCholecystectomyLos version '0.1.0'

// DRAFT, not clinically validated. PNE-style indicator (AGENAS Programma
// Nazionale Esiti): ordinary inpatient admissions with laparoscopic
// cholecystectomy (ICD-9-CM procedure 51.23) whose post-operative stay
// (discharge date minus surgery date) is under 3 days.
//
// Known differences from the PNE protocol, for clinical review:
// - patient-based (one admission per patient), whereas PNE counts admissions;
// - no PNE exclusions (e.g. other major procedures in the same admission);
// - "ordinary admission" approximated by Encounter.class IMP or ACUTE.
//
// Dates are compared in memory, not pushed into FHIR search (HAPI limitation).

using FHIR version '4.0.1'

parameter "Measurement Period" Interval<DateTime>

context Patient

define "ICD9CM": 'http://hl7.org/fhir/sid/icd-9-cm'

// Retrieve into named definitions, then filter in memory: HAPI fails when it
// tries to push these where-clauses into FHIR search parameters.
define "Encounters": [Encounter]
define "Procedures": [Procedure]

define "Ordinary Admissions":
  "Encounters" E
    where E.class.code.value in { 'IMP', 'ACUTE' }
      and E.period.start.value in "Measurement Period"
      and E.period.end.value is not null

define "Lap Cholecystectomies":
  "Procedures" P
    where exists (
      P.code.coding X where X.system.value = "ICD9CM" and X.code.value = '51.23'
    )

define "Cholecystectomy Admissions":
  "Ordinary Admissions" E
    where exists (
      "Lap Cholecystectomies" P
        where P.encounter.reference.value = 'Encounter/' + E.id.value
    )

define "Initial Population":
  exists "Cholecystectomy Admissions"

define "Denominator":
  "Initial Population"

define "Numerator":
  exists (
    "Cholecystectomy Admissions" E
      where exists (
        "Lap Cholecystectomies" P
          where P.encounter.reference.value = 'Encounter/' + E.id.value
            and days between date from (P.performed as FHIR.dateTime).value
              and date from E.period.end.value < 3
      )
  )
