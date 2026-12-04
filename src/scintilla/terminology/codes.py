"""Coded concepts with labels from Scintilla's own tables, Italian first.

FHIR ``display`` and ``text`` are untrusted free text (AGENTS.md rule 11), so
outputs carry a validated code plus a label from these tables. Codes not in a
table get a fixed "not in table" label; the code itself still identifies them.
"""

from __future__ import annotations

import re
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field

from scintilla.terminology.loinc import LOINC_LABELS, Label


class CodeSystem(StrEnum):
    LOINC = "LOINC"
    SNOMED_CT = "SNOMED_CT"
    ICD9CM = "ICD9CM"
    ICD10 = "ICD10"
    ATC = "ATC"
    RXNORM = "RXNORM"
    ACT_CODE = "ACT_CODE"
    AIC = "AIC"  # Italian medicinal product authorisation code (AIFA)


# International defaults. Deployments get theirs from a regional profile
# (scintilla.profiles), which may add national URIs for the same systems.
SYSTEM_URIS: dict[str, CodeSystem] = {
    "http://loinc.org": CodeSystem.LOINC,
    "http://snomed.info/sct": CodeSystem.SNOMED_CT,
    "http://hl7.org/fhir/sid/icd-9-cm": CodeSystem.ICD9CM,
    "http://hl7.org/fhir/sid/icd-10": CodeSystem.ICD10,
    "http://www.whocc.no/atc": CodeSystem.ATC,
    "http://www.nlm.nih.gov/research/umls/rxnorm": CodeSystem.RXNORM,
    "http://terminology.hl7.org/CodeSystem/v3-ActCode": CodeSystem.ACT_CODE,
}

# Format check per system. A code failing its pattern is dropped, not echoed.
CODE_PATTERNS: dict[CodeSystem, re.Pattern[str]] = {
    CodeSystem.LOINC: re.compile(r"^[0-9]{1,7}-[0-9]$"),
    CodeSystem.SNOMED_CT: re.compile(r"^[0-9]{6,18}$"),
    CodeSystem.ICD9CM: re.compile(r"^(?:[0-9]{3}|V[0-9]{2}|E[0-9]{3})(?:\.[0-9]{1,2})?$"),
    CodeSystem.ICD10: re.compile(r"^[A-Z][0-9]{2}(?:\.[0-9A-Z]{1,4})?$"),
    CodeSystem.ATC: re.compile(r"^[A-Z](?:[0-9]{2}(?:[A-Z](?:[A-Z](?:[0-9]{2})?)?)?)?$"),
    CodeSystem.RXNORM: re.compile(r"^[0-9]{1,9}$"),
    CodeSystem.AIC: re.compile(r"^[0-9]{6,9}$"),
    CodeSystem.ACT_CODE: re.compile(r"^[A-Z]{2,10}$"),
}

UNKNOWN = Label("Codice non in tabella", "Code not in table")

LABELS: dict[CodeSystem, dict[str, Label]] = {
    CodeSystem.LOINC: LOINC_LABELS,
    CodeSystem.SNOMED_CT: {
        "44054006": Label("Diabete mellito di tipo 2", "Diabetes mellitus type 2"),
        "15777000": Label("Prediabete", "Prediabetes"),
        "38341003": Label("Ipertensione arteriosa", "Hypertensive disorder"),
        "59621000": Label("Ipertensione essenziale", "Essential hypertension"),
        "55822004": Label("Iperlipidemia", "Hyperlipidemia"),
        "162864005": Label("Obesità (BMI 30+)", "Obesity (BMI 30+)"),
        "271737000": Label("Anemia", "Anemia"),
        "195662009": Label("Faringite virale acuta", "Acute viral pharyngitis"),
        "10509002": Label("Bronchite acuta", "Acute bronchitis"),
        "444814009": Label("Sinusite virale", "Viral sinusitis"),
        "40055000": Label("Sinusite cronica", "Chronic sinusitis"),
        "233604007": Label("Polmonite", "Pneumonia"),
        "13645005": Label(
            "Broncopneumopatia cronica ostruttiva", "Chronic obstructive lung disease"
        ),
        "53741008": Label("Coronaropatia", "Coronary arteriosclerosis"),
        "84114007": Label("Insufficienza cardiaca", "Heart failure"),
        "431855005": Label("Malattia renale cronica stadio 1", "Chronic kidney disease stage 1"),
        "91936005": Label("Allergia alla penicillina", "Allergy to penicillin"),
        "300916003": Label("Allergia al lattice", "Latex allergy"),
        "232347008": Label("Allergia agli acari della polvere", "Dust mite allergy"),
        "185349003": Label("Visita di controllo", "Encounter for check up"),
        "162673000": Label("Visita medica generale", "General examination of patient"),
        "50849002": Label("Accesso in pronto soccorso", "Emergency room admission"),
    },
    CodeSystem.ICD9CM: {
        "250.00": Label(
            "Diabete mellito tipo II senza complicanze", "Type II diabetes without complication"
        ),
        "401.9": Label(
            "Ipertensione essenziale non specificata", "Essential hypertension, unspecified"
        ),
        "272.4": Label(
            "Iperlipidemia, altra e non specificata", "Other and unspecified hyperlipidemia"
        ),
        "428.0": Label(
            "Insufficienza cardiaca congestizia", "Congestive heart failure, unspecified"
        ),
        "414.01": Label("Aterosclerosi coronarica", "Coronary atherosclerosis of native vessel"),
        "496": Label(
            "Ostruzione cronica delle vie respiratorie", "Chronic airway obstruction, NEC"
        ),
        "486": Label("Polmonite, agente non specificato", "Pneumonia, organism unspecified"),
        "584.9": Label("Insufficienza renale acuta", "Acute kidney failure, unspecified"),
    },
    CodeSystem.ICD10: {},
    CodeSystem.ATC: {
        "A10BA02": Label("Metformina", "Metformin"),
        "C09AA02": Label("Enalapril", "Enalapril"),
        "C09AA03": Label("Lisinopril", "Lisinopril"),
        "C08CA01": Label("Amlodipina", "Amlodipine"),
        "C10AA01": Label("Simvastatina", "Simvastatin"),
        "C10AA05": Label("Atorvastatina", "Atorvastatin"),
        "B01AC06": Label("Acido acetilsalicilico", "Acetylsalicylic acid"),
        "C07AB07": Label("Bisoprololo", "Bisoprolol"),
        "C03CA01": Label("Furosemide", "Furosemide"),
        "A02BC01": Label("Omeprazolo", "Omeprazole"),
        "N02BE01": Label("Paracetamolo", "Paracetamol"),
        "J01CA04": Label("Amoxicillina", "Amoxicillin"),
        "H03AA01": Label("Levotiroxina", "Levothyroxine"),
    },
    CodeSystem.AIC: {},
    CodeSystem.RXNORM: {
        "314076": Label("Lisinopril 10 mg compresse", "Lisinopril 10 MG Oral Tablet"),
        "197361": Label("Amlodipina 5 mg compresse", "Amlodipine 5 MG Oral Tablet"),
        "312961": Label("Simvastatina 20 mg compresse", "Simvastatin 20 MG Oral Tablet"),
        "860975": Label(
            "Metformina 500 mg compresse a rilascio prolungato",
            "Metformin 500 MG 24HR Extended Release Oral Tablet",
        ),
    },
    CodeSystem.ACT_CODE: {
        "AMB": Label("Ambulatoriale", "Ambulatory"),
        "EMER": Label("Emergenza", "Emergency"),
        "IMP": Label("Ricovero", "Inpatient"),
        "ACUTE": Label("Ricovero per acuti", "Inpatient acute"),
        "NONAC": Label("Ricovero non acuto", "Inpatient non-acute"),
        "OBSENC": Label("Osservazione", "Observation encounter"),
        "PRENC": Label("Pre-ricovero", "Pre-admission"),
        "SS": Label("Day hospital", "Short stay"),
        "HH": Label("Assistenza domiciliare", "Home health"),
        "VR": Label("Televisita", "Virtual"),
    },
}


class CodedValue(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    system: CodeSystem
    code: str
    label_it: str = Field(description="Label from Scintilla's table, not from FHIR")
    label_en: str


CODED_VALUE_FIELDS = frozenset(CodedValue.model_fields)


def coded(system: CodeSystem, code: object) -> CodedValue | None:
    if not isinstance(code, str) or not CODE_PATTERNS[system].fullmatch(code):
        return None
    label = LABELS[system].get(code, UNKNOWN)
    return CodedValue(system=system, code=code, label_it=label.it, label_en=label.en)


class Terminology:
    """Maps coding-system URIs to Scintilla code systems. ``display``/``text`` are never read."""

    def __init__(self, uris: dict[str, CodeSystem]) -> None:
        self._uris = dict(uris)

    def system_for(self, uri: object) -> CodeSystem | None:
        return self._uris.get(uri) if isinstance(uri, str) else None

    def uris_for(self, system: CodeSystem) -> list[str]:
        return [uri for uri, s in self._uris.items() if s is system]

    def from_coding(
        self, coding: object, allowed: frozenset[CodeSystem] | None = None
    ) -> CodedValue | None:
        if not isinstance(coding, dict):
            return None
        system = self.system_for(coding.get("system"))
        if system is None or (allowed is not None and system not in allowed):
            return None
        return coded(system, coding.get("code"))

    def from_concept(
        self, concept: object, allowed: frozenset[CodeSystem] | None = None
    ) -> CodedValue | None:
        """First recognised coding of a CodeableConcept."""
        if not isinstance(concept, dict):
            return None
        codings = concept.get("coding")
        if not isinstance(codings, list):
            return None
        for coding in codings:
            value = self.from_coding(coding, allowed)
            if value is not None:
                return value
        return None


INTERNATIONAL = Terminology(SYSTEM_URIS)


def from_coding(coding: object, allowed: frozenset[CodeSystem] | None = None) -> CodedValue | None:
    return INTERNATIONAL.from_coding(coding, allowed)


def from_concept(
    concept: object, allowed: frozenset[CodeSystem] | None = None
) -> CodedValue | None:
    return INTERNATIONAL.from_concept(concept, allowed)
