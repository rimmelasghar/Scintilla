"""Oscuramento: drop resources the patient chose to obscure (FSE 2.0, ADR-0010).

Obscured items vanish from results with no marker, count or gap, so a client
can't tell that anything was hidden. The policy decision supplies what to hide;
tools apply it here before projecting.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from scintilla.fhir.access import as_dict, as_list

_CODED_FIELDS = ("code", "medicationCodeableConcept", "type", "vaccineCode")


@dataclass(frozen=True, slots=True)
class Obscured:
    refs: frozenset[str] = field(default_factory=frozenset)  # "Observation/123"
    codes: frozenset[str] = field(default_factory=frozenset)  # "system|code"
    labels: frozenset[str] = field(default_factory=frozenset)  # meta.security "system|code"

    @property
    def empty(self) -> bool:
        return not (self.refs or self.codes or self.labels)


NOTHING = Obscured()


def is_obscured(resource: dict[str, Any], obscured: Obscured) -> bool:
    if obscured.empty:
        return False
    rtype, rid = resource.get("resourceType"), resource.get("id")
    if isinstance(rtype, str) and isinstance(rid, str) and f"{rtype}/{rid}" in obscured.refs:
        return True
    if obscured.codes:
        for key in _CODED_FIELDS:
            value = resource.get(key)
            for concept in value if isinstance(value, list) else [value]:
                for coding in as_list(as_dict(concept).get("coding")):
                    coding = as_dict(coding)
                    if f"{coding.get('system')}|{coding.get('code')}" in obscured.codes:
                        return True
    if obscured.labels:
        for label in as_list(as_dict(resource.get("meta")).get("security")):
            label = as_dict(label)
            if f"{label.get('system')}|{label.get('code')}" in obscured.labels:
                return True
    return False


def visible(resources: list[dict[str, Any]], obscured: Obscured) -> list[dict[str, Any]]:
    return [r for r in resources if not is_obscured(r, obscured)]
