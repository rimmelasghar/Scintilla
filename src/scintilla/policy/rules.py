"""FHIR-backed care-relationship and consent checks.

Both fail closed: missing data or an upstream error means "no".
"""

from __future__ import annotations

from scintilla.auth.principal import Principal
from scintilla.config import ConsentSettings
from scintilla.fhir import queries
from scintilla.fhir.client import FhirClient
from scintilla.policy import consent as consent_rules
from scintilla.policy.consent import ConsentResult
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
    """Evaluates the patient's active Consents with FSE 2.0 semantics (policy/consent.py)."""

    def __init__(self, fhir: FhirClient, settings: ConsentSettings) -> None:
        self._fhir = fhir
        self._settings = settings

    async def evaluate(self, patient_id: str, purpose: PurposeOfUse) -> ConsentResult:
        result = await self._fhir.search(
            "Consent",
            queries.active_consents(patient_id=patient_id, count=self._settings.max_consents),
            max_resources=self._settings.max_consents,
        )
        if result.truncated:
            # Couldn't see every consent, so can't prove there is no opposition.
            return ConsentResult(permitted=False)
        # ConsentError propagates: the engine turns any checker error into a deny.
        return consent_rules.evaluate(result.resources, purpose, self._settings)
