"""LOINC labels for common laboratory tests, Italian first (ARCHITECTURE.md §8).

Labels come from this table, never from FHIR `display` strings, which are
untrusted free text.
"""

from __future__ import annotations

from typing import NamedTuple


class Label(NamedTuple):
    it: str
    en: str


LOINC_LABELS: dict[str, Label] = {
    "4548-4": Label("Emoglobina glicata (HbA1c)", "Hemoglobin A1c"),
    "2339-0": Label("Glucosio", "Glucose"),
    "2093-3": Label("Colesterolo totale", "Cholesterol, total"),
    "2085-9": Label("Colesterolo HDL", "HDL cholesterol"),
    "18262-6": Label("Colesterolo LDL (diretto)", "LDL cholesterol (direct)"),
    "2571-8": Label("Trigliceridi", "Triglycerides"),
    "2160-0": Label("Creatinina", "Creatinine"),
    "33914-3": Label("Filtrato glomerulare stimato (eGFR)", "Estimated GFR"),
    "718-7": Label("Emoglobina", "Hemoglobin"),
    "2823-3": Label("Potassio", "Potassium"),
    "2951-2": Label("Sodio", "Sodium"),
    "8480-6": Label("Pressione sistolica", "Systolic blood pressure"),
    "8462-4": Label("Pressione diastolica", "Diastolic blood pressure"),
    "39156-5": Label("Indice di massa corporea (BMI)", "Body mass index"),
}

UNKNOWN = Label("Codice LOINC non in tabella", "LOINC code not in table")


def label_for(code: str) -> Label:
    return LOINC_LABELS.get(code, UNKNOWN)
