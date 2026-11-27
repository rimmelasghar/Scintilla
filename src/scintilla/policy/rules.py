"""FHIR-backed care-relationship and consent checks.

Both fail closed: missing data or an upstream error means "no".
"""

from __future__ import annotations

from scintilla.auth.principal import Principal
from scintilla.fhir import queries
from scintilla.fhir.client import FhirClient
from scintilla.policy.models import PurposeOfUse


class CareTeamRelationship:
    """Allows access when the caller is an active participant in a CareTeam of the patient.

    Open question (ARCHITECTURE.md §14): CareTeam may not be populated in target
    deployments. A customer hook can replace this checker.
    """

    def __init__(self, fhir: FhirClient) -> None:
        self._fhir = fhir

    async def has_relationship(self, principal: Principal, patient_id: str) -> bool:
        if principal.practitioner_id is None:
            return False
        result = await self._fhir.search(
            "CareTeam",
            queries.care_team_membership(
                patient_id=patient_id, practitioner_id=principal.practitioner_id
            ),
            max_resources=1,
        )
        return len(result.resources) > 0


class FhirConsentChecker:
    """Denies when any active Consent for the patient has a top-level `deny` provision.

    v0.1 is deliberately coarse: a deny provision blocks every purpose. Purpose-
    and actor-specific provisions, and FSE opposition flags, come in a later slice.
    """

    def __init__(self, fhir: FhirClient) -> None:
        self._fhir = fhir

    async def permits(self, patient_id: str, purpose: PurposeOfUse) -> bool:
        result = await self._fhir.search(
            "Consent", queries.active_consents(patient_id=patient_id), max_resources=50
        )
        if result.truncated:
            # Couldn't see every consent, so can't prove there is no opposition.
            return False
        for consent in result.resources:
            provision = consent.get("provision")
            if isinstance(provision, dict) and provision.get("type") == "deny":
                return False
        return True
