"""Measure validation harness: ``python -m scintilla.cql.validate [measure-id ...]``.

For each measure, reads its cohort spec (``deploy/docker/seed/validation/<id>.json``:
synthetic patients, the expected population membership of each, and a
plain-language reason), evaluates every patient one by one on the CQL engine and
compares. Exit code 0 only when every case matches.

Clinicians review the cohort spec, not the CQL: if every "why" is right and the
harness passes, the logic does what the reviewers agreed. A passing run is the
evidence recorded in the registry entry's ``validation`` block (ADR-0013).

DEV ONLY: refuses any CQL engine that isn't the local compose stack, because it
asks for patient-level results, which no MCP tool ever returns.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from pydantic import ValidationError

from scintilla.config import Environment, Settings
from scintilla.cql.client import POPULATION_CODES, CqlEngine
from scintilla.cql.registry import MeasureRegistry
from scintilla.fhir.client import FhirClient

DEV_HOSTS = frozenset({"localhost", "127.0.0.1", "hapi"})
DEFAULT_DIR = Path("deploy/docker/seed/validation")


@dataclass
class MeasureResult:
    measure_id: str
    passed: int = 0
    failures: list[dict[str, Any]] = field(default_factory=list)
    expected_counts: dict[str, int] = field(default_factory=dict)
    actual_counts: dict[str, int] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return not self.failures


async def validate_measure(
    engine: CqlEngine, registry: MeasureRegistry, spec: dict[str, Any]
) -> MeasureResult:
    measure = registry.get(spec["measure_id"])
    result = MeasureResult(spec["measure_id"])
    if measure is None:
        result.failures.append({"patient": None, "why": "measure not in registry"})
        return result
    start, end = date.fromisoformat(spec["period_start"]), date.fromisoformat(spec["period_end"])
    for case in spec["cases"]:
        report = await engine.evaluate_subject(
            measure, period_start=start, period_end=end, patient_id=case["patient"]
        )
        actual = {code: report.counts.get(code, 0) > 0 for code in case["expect"]}
        for code, member in case["expect"].items():
            result.expected_counts[code] = result.expected_counts.get(code, 0) + int(member)
            result.actual_counts[code] = result.actual_counts.get(code, 0) + int(actual[code])
        if actual == case["expect"]:
            result.passed += 1
        else:
            result.failures.append(
                {
                    "patient": case["patient"],
                    "expected": case["expect"],
                    "actual": actual,
                    "why": case["why"],
                }
            )
    return result


def load_specs(directory: Path, ids: list[str]) -> list[dict[str, Any]]:
    paths = [directory / f"{i}.json" for i in ids] if ids else sorted(directory.glob("*.json"))
    specs = []
    for path in paths:
        spec = json.loads(path.read_text(encoding="utf-8"))
        for case in spec["cases"]:
            if set(case["expect"]) - set(POPULATION_CODES):
                raise ValueError(f"{path.name}: unknown population code in {case['patient']}")
        specs.append(spec)
    return specs


async def _run(settings: Settings, specs: list[dict[str, Any]]) -> list[MeasureResult]:
    base = str(settings.cql.base_url or settings.fhir.base_url)
    client = FhirClient(settings.fhir.model_copy(update={"base_url": base, "read_timeout_s": 120}))
    engine = CqlEngine(client)
    registry = MeasureRegistry.load(settings.cql.registry_path, allow_drafts=True)
    try:
        return [await validate_measure(engine, registry, spec) for spec in specs]
    finally:
        await client.aclose()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("measure_ids", nargs="*", help="default: every spec in --dir")
    parser.add_argument("--dir", type=Path, default=DEFAULT_DIR)
    args = parser.parse_args()
    try:
        settings = Settings()
    except ValidationError:
        print("invalid settings", file=sys.stderr)
        return 2
    base = str(settings.cql.base_url or settings.fhir.base_url)
    if settings.env is not Environment.DEV or (urlsplit(base).hostname or "") not in DEV_HOSTS:
        print(
            "refusing: the harness runs only in dev against the local compose stack",
            file=sys.stderr,
        )
        return 2

    results = asyncio.run(_run(settings, load_specs(args.dir, args.measure_ids)))
    for r in results:
        total = r.passed + len(r.failures)
        print(f"{'PASS' if r.ok else 'FAIL'} {r.measure_id}: {r.passed}/{total} cases")
        print(f"  expected counts {r.expected_counts}")
        print(f"  actual counts   {r.actual_counts}")
        for f in r.failures:
            print(f"  MISMATCH {f.get('patient')}: {f['why']}")
            print(f"    expected {f.get('expected')}")
            print(f"    actual   {f.get('actual')}")
    return 0 if all(r.ok for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
