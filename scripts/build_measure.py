"""Package a CQL measure as FHIR Library + Measure resources and print its hash.

    uv run python scripts/build_measure.py \\
        --cql deploy/docker/seed/measures/ScintillaHipFractureSurgery2Days.cql \\
        --measure-id hip-fracture-surgery-2-days --name HipFractureSurgery2Days \\
        --version 0.1.0 --out deploy/docker/seed/measures

Writes Library-<LibraryName>.json and Measure-<measure-id>.json next to each
other (proportion scoring: initial-population, denominator, numerator), and
prints the SHA-256 of the CQL bytes for the registry's ``library_sha256``. The
CQL is normalised to LF first so the hash is stable across platforms.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import re
from pathlib import Path

CANONICAL_BASE = "http://scintilla.dev/fhir"
POPULATIONS = (
    ("initial-population", "Initial Population"),
    ("denominator", "Denominator"),
    ("numerator", "Numerator"),
)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cql", type=Path, required=True)
    parser.add_argument("--measure-id", required=True)
    parser.add_argument("--name", required=True, help="Measure.name (no spaces)")
    parser.add_argument("--version", required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()

    cql = args.cql.read_bytes().replace(b"\r\n", b"\n")
    args.cql.write_bytes(cql)
    match = re.search(rb"^library\s+(\w+)\s+version\s+'([^']+)'", cql, re.MULTILINE)
    if match is None:
        parser.error("CQL must start with: library <Name> version '<x.y.z>'")
    lib_name, lib_version = match.group(1).decode(), match.group(2).decode()
    if lib_version != args.version:
        parser.error(f"CQL library version {lib_version} != --version {args.version}")

    lib_url = f"{CANONICAL_BASE}/Library/{lib_name}"
    library = {
        "resourceType": "Library",
        "id": lib_name,
        "url": lib_url,
        "version": lib_version,
        "name": lib_name,
        "status": "draft",
        "type": {
            "coding": [
                {
                    "system": "http://terminology.hl7.org/CodeSystem/library-type",
                    "code": "logic-library",
                }
            ]
        },
        "content": [{"contentType": "text/cql", "data": base64.b64encode(cql).decode()}],
    }
    measure = {
        "resourceType": "Measure",
        "id": args.measure_id,
        "url": f"{CANONICAL_BASE}/Measure/{args.measure_id}",
        "version": args.version,
        "name": args.name,
        "status": "draft",
        "library": [f"{lib_url}|{lib_version}"],
        "scoring": {
            "coding": [
                {
                    "system": "http://terminology.hl7.org/CodeSystem/measure-scoring",
                    "code": "proportion",
                }
            ]
        },
        # HAPI requires ids on group and population elements.
        "group": [
            {
                "id": "group-1",
                "population": [
                    {
                        "id": code,
                        "code": {
                            "coding": [
                                {
                                    "system": "http://terminology.hl7.org/CodeSystem/measure-population",
                                    "code": code,
                                }
                            ]
                        },
                        "criteria": {"language": "text/cql-identifier", "expression": expression},
                    }
                    for code, expression in POPULATIONS
                ],
            }
        ],
    }
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / f"Library-{lib_name}.json").write_text(
        json.dumps(library, indent=2) + "\n", encoding="utf-8"
    )
    (args.out / f"Measure-{args.measure_id}.json").write_text(
        json.dumps(measure, indent=2) + "\n", encoding="utf-8"
    )
    print(
        json.dumps(
            {
                "library_url": lib_url,
                "library_version": lib_version,
                "measure_url": measure["url"],
                "library_sha256": hashlib.sha256(cql).hexdigest(),
            }
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
