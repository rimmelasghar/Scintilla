"""Regional HL7 Italia / FSE 2.0 profiles (ADR-0012).

A profile says which identifier and coding-system URIs a region's FHIR server
uses. Every entry is either ``confirmed`` (an international standard, or checked
by the region with ``python -m scintilla.profiles.probe``) or ``to_confirm``.
Outside ``ENV=dev`` the server refuses to start while any entry is unconfirmed:
a guessed URI would silently hide data or break patient lookup.
"""

from __future__ import annotations

import json
from enum import StrEnum
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from scintilla.terminology.codes import CodeSystem, Terminology

PACKAGED = Path(__file__).parent
_URI = r"^(https?://[A-Za-z0-9._~:/?#@!$&'()*+,;=%-]+|urn:oid:[0-2](\.[0-9]+)+)$"


class Status(StrEnum):
    CONFIRMED = "confirmed"
    TO_CONFIRM = "to_confirm"


class Entry(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    uri: str = Field(pattern=_URI)
    status: Status
    note: str | None = Field(default=None, max_length=500)


class RegionalProfile(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str = Field(pattern=r"^[a-z][a-z0-9-]{2,63}$")
    title: str = Field(min_length=3, max_length=200)
    version: str = Field(pattern=r"^[0-9]+\.[0-9]+\.[0-9]+$")
    extends: str | None = Field(default=None, pattern=r"^[a-z][a-z0-9-]{2,63}$")
    confirmed_by: str | None = Field(
        default=None, max_length=200, description="Who confirmed the to_confirm entries, and when"
    )
    identifiers: dict[Literal["codice_fiscale"], Entry] = Field(default_factory=dict)
    code_systems: dict[CodeSystem, list[Entry]] = Field(default_factory=dict)

    def unconfirmed(self) -> list[str]:
        out = [
            f"identifiers.{k}"
            for k, e in self.identifiers.items()
            if e.status is not Status.CONFIRMED
        ]
        for system, entries in self.code_systems.items():
            out += [
                f"code_systems.{system.value}[{e.uri}]"
                for e in entries
                if e.status is not Status.CONFIRMED
            ]
        return out

    def identifier_uri(self, name: Literal["codice_fiscale"]) -> str:
        entry = self.identifiers.get(name)
        if entry is None:
            raise ValueError(f"profile {self.id} defines no {name} identifier")
        return entry.uri

    def terminology(self) -> Terminology:
        uris: dict[str, CodeSystem] = {}
        for system, entries in self.code_systems.items():
            for entry in entries:
                if uris.setdefault(entry.uri, system) is not system:
                    raise ValueError(f"profile {self.id}: {entry.uri} mapped to two systems")
        return Terminology(uris)


def _read(path: Path) -> RegionalProfile:
    return RegionalProfile.model_validate(json.loads(path.read_text(encoding="utf-8")))


def load_profile(path: Path | None = None) -> RegionalProfile:
    """Load a profile; ``extends`` merges a packaged base (region entries win)."""
    profile = _read(path or PACKAGED / "hl7-italia-base.json")
    if profile.extends is None:
        return profile
    base_path = PACKAGED / f"{profile.extends}.json"
    if not base_path.is_file():
        raise ValueError(f"unknown base profile {profile.extends}")
    base = _read(base_path)
    systems: dict[CodeSystem, list[Entry]] = {k: list(v) for k, v in base.code_systems.items()}
    for system, entries in profile.code_systems.items():
        regional = {e.uri for e in entries}
        systems[system] = list(entries) + [
            e for e in systems.get(system, []) if e.uri not in regional
        ]
    return profile.model_copy(
        update={
            "identifiers": {**base.identifiers, **profile.identifiers},
            "code_systems": systems,
        }
    )
