library ScintillaDiabetesHbA1cTesting version '0.1.0'

// DEV SAMPLE, not clinically validated. Proportion of patients with type 2
// diabetes who had at least one HbA1c result during the measurement period.
// Used to exercise the approved-registry pipeline against the dev stack only.
//
// The date check runs in memory ((O.effective as FHIR.dateTime).value in ...)
// rather than as `during` on the retrieve: HAPI's search push-down of that
// date filter fails with a CompositeParam/DateParam cast error.

using FHIR version '4.0.1'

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

define "HbA1c Tests":
  [Observation: "Hemoglobin A1c"]

define "Numerator":
  exists ("HbA1c Tests" O where (O.effective as FHIR.dateTime).value in "Measurement Period")
