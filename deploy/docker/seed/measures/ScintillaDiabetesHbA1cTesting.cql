library ScintillaDiabetesHbA1cTesting version '0.1.0'

// DEV SAMPLE, not clinically validated. Proportion of patients with type 2
// diabetes who had at least one HbA1c result during the measurement period.
// Used to exercise the approved-registry pipeline against the dev stack only.

using FHIR version '4.0.1'

include FHIRHelpers version '4.0.1' called FHIRHelpers

codesystem "LOINC": 'http://loinc.org'
codesystem "SNOMEDCT": 'http://snomed.info/sct'

code "Diabetes mellitus type 2": '44054006' from "SNOMEDCT"
code "Hemoglobin A1c": '4548-4' from "LOINC"

parameter "Measurement Period" Interval<DateTime>

context Patient

define "Initial Population":
  exists ([Condition: "Diabetes mellitus type 2"])

define "Denominator":
  "Initial Population"

define "Numerator":
  exists (
    [Observation: "Hemoglobin A1c"] O
      where FHIRHelpers.ToDateTime(O.effective as FHIR.dateTime) during "Measurement Period"
  )
