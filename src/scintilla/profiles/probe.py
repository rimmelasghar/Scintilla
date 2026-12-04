"""Conformance probe: ``python -m scintilla.profiles.probe [--sample N]`` (ADR-0012).

Run it with the region's TEST FHIR server configured (synthetic or test
content). It reads a small sample of resources with Scintilla's own service
credentials and reports which identifier and coding-system URIs actually occur,
and the shapes of Consent resources, compared with the active profile.

Output is URIs, element paths and counts only: never identifier values, codes,
names or any other content. The report is the evidence a region's FSE team
reviews before marking profile entries ``confirmed``.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from collections import Counter
from typing import Any

from pydantic import ValidationError

from scintilla.config import Settings
from scintilla.fhir.access import as_dict, as_list
from scintilla.fhir.auth import ServiceTokenProvider
from scintilla.fhir.client import FhirClient
from scintilla.profiles import RegionalProfile, Status, load_profile

# resource type -> coded element paths whose coding systems we count
CODED_PATHS: dict[str, tuple[str, ...]] = {
    "Condition": ("code",),
    "Observation": ("code",),
    "MedicationRequest": ("medicationCodeableConcept",),
    "MedicationStatement": ("medicationCodeableConcept",),
    "Medication": ("code",),
    "Encounter": ("class", "type"),
    "AllergyIntolerance": ("code",),
}


def _systems(value: Any) -> list[str]:
    """Coding systems in a Coding, a CodeableConcept, or a list of either."""
    out: list[str] = []
    for item in value if isinstance(value, list) else [value]:
        item = as_dict(item)
        if isinstance(item.get("system"), str):  # a bare Coding (Encounter.class)
            out.append(item["system"])
        for coding in as_list(item.get("coding")):
            system = as_dict(coding).get("system")
            if isinstance(system, str):
                out.append(system)
    return out


def summarise(
    resources: dict[str, list[dict[str, Any]]], profile: RegionalProfile
) -> dict[str, Any]:
    known = {e.uri: (s.value, e.status.value) for s, es in profile.code_systems.items() for e in es}
    identifier_systems: Counter[str] = Counter()
    for patient in resources.get("Patient", []):
        for ident in as_list(patient.get("identifier")):
            system = as_dict(ident).get("system")
            if isinstance(system, str):
                identifier_systems[system] += 1

    coding: dict[str, Counter[str]] = {}
    for rtype, paths in CODED_PATHS.items():
        for resource in resources.get(rtype, []):
            for path in paths:
                for system in _systems(resource.get(path)):
                    coding.setdefault(f"{rtype}.{path}", Counter())[system] += 1

    consent_shapes: Counter[str] = Counter()
    for consent in resources.get("Consent", []):
        top = as_dict(consent.get("provision"))
        parts = [f"status={consent.get('status')}", f"provision.type={top.get('type')}"]
        parts += [f"category={s}" for s in sorted(set(_systems(consent.get("category"))))]
        if top.get("purpose"):
            parts.append("has provision.purpose")
        nested = as_list(top.get("provision"))
        for key in ("data", "code", "securityLabel"):
            if any(as_dict(n).get(key) for n in nested):
                parts.append(f"nested deny by {key}")
        consent_shapes[" | ".join(parts)] += 1

    cf = profile.identifiers.get("codice_fiscale")
    return {
        "profile": {
            "id": profile.id,
            "version": profile.version,
            "unconfirmed": profile.unconfirmed(),
        },
        "sampled": {rtype: len(items) for rtype, items in resources.items()},
        "patient_identifier_systems": {
            system: {"count": n, "is_profile_codice_fiscale": cf is not None and system == cf.uri}
            for system, n in identifier_systems.most_common()
        },
        "coding_systems": {
            path: {
                system: {
                    "count": n,
                    "profile": known.get(system, ("not in profile", None))[0],
                    "status": known.get(system, (None, None))[1],
                }
                for system, n in counter.most_common()
            }
            for path, counter in sorted(coding.items())
        },
        "consent_shapes": dict(consent_shapes.most_common()),
    }


async def _probe(settings: Settings, sample: int) -> dict[str, Any]:
    profile = load_profile(settings.profile.path)
    credentials = ServiceTokenProvider(settings.fhir) if settings.fhir.auth_mode != "none" else None
    client = FhirClient(settings.fhir, credentials=credentials)
    resources: dict[str, list[dict[str, Any]]] = {}
    try:
        for rtype in ("Patient", *CODED_PATHS, "Consent"):
            result = await client.search(rtype, [("_count", str(sample))], max_resources=sample)
            resources[rtype] = result.resources
    finally:
        await client.aclose()
    return summarise(resources, profile)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sample", type=int, default=100, help="resources per type (1-1000)")
    args = parser.parse_args()
    if not 1 <= args.sample <= 1000:
        parser.error("--sample must be between 1 and 1000")
    try:
        settings = Settings()
    except ValidationError:
        print("invalid settings", file=sys.stderr)
        return 2
    report = asyncio.run(_probe(settings, args.sample))
    print(json.dumps(report, indent=2))
    unconfirmed = report["profile"]["unconfirmed"]
    if unconfirmed:
        print(
            f"\n{len(unconfirmed)} profile entries still {Status.TO_CONFIRM.value}: compare them "
            "with the systems above, then update the regional profile.",
            file=sys.stderr,
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
