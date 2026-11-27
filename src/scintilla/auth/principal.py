"""The authenticated caller, built only from verified token claims (AGENTS.md rule 8)."""

from __future__ import annotations

import re
from collections.abc import Mapping

from pydantic import BaseModel, ConfigDict

from scintilla.config import AuthSettings
from scintilla.policy.models import PurposeOfUse, Role

_FHIR_ID = re.compile(r"^[A-Za-z0-9\-.]{1,64}$")


class Principal(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    subject: str
    client_id: str
    org: str | None
    roles: frozenset[Role]
    scopes: frozenset[str]
    purposes: frozenset[PurposeOfUse]
    # FHIR Practitioner id used for care-relationship checks.
    practitioner_id: str | None


def principal_from_claims(
    *,
    client_id: str,
    scopes: list[str],
    claims: Mapping[str, object],
    auth: AuthSettings,
) -> Principal | None:
    """Return a Principal, or None when the claims can't identify a caller.

    Unknown roles and purposes are dropped, never guessed: a typo in the IdP
    configuration must reduce access, not widen it.
    """
    subject = claims.get("sub")
    if not isinstance(subject, str) or not subject:
        return None

    roles: set[Role] = set()
    for raw in _as_str_list(claims.get(auth.roles_claim)):
        mapped = auth.role_mapping.get(raw)
        if mapped is not None and mapped in Role.__members__.values():
            roles.add(Role(mapped))

    purposes = {
        PurposeOfUse(p)
        for p in _as_str_list(claims.get(auth.purpose_claim))
        if p in PurposeOfUse.__members__.values()
    }

    org = claims.get(auth.org_claim)
    practitioner = claims.get(auth.practitioner_claim)
    return Principal(
        subject=subject,
        client_id=client_id,
        org=org if isinstance(org, str) else None,
        roles=frozenset(roles),
        scopes=frozenset(scopes),
        purposes=frozenset(purposes),
        practitioner_id=(
            practitioner
            if isinstance(practitioner, str) and _FHIR_ID.fullmatch(practitioner)
            else None
        ),
    )


def _as_str_list(value: object) -> list[str]:
    if isinstance(value, str):
        return value.split()
    if isinstance(value, list):
        return [v for v in value if isinstance(v, str)]
    return []
