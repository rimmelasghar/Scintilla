"""Regional HL7 Italia profiles and the conformance probe (ADR-0012)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from scintilla.app import UnsafeProfileError, create_app
from scintilla.audit.store import InMemoryAuditStore
from scintilla.config import Environment, ProfileSettings
from scintilla.profiles import load_profile
from scintilla.profiles.probe import summarise
from scintilla.terminology.codes import CodeSystem
from tests.conftest import CODICE_FISCALE, FIXTURES, load_fixture, make_settings
from tests.security.test_startup import prod_overrides

NATIONAL_ICD9 = "urn:oid:2.16.840.1.113883.2.9.6.2.7"  # example national alias for tests


def write(tmp_path: Path, data: dict[str, Any]) -> Path:
    path = tmp_path / "profile.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def confirmed_region(tmp_path: Path) -> Path:
    return write(
        tmp_path,
        {
            "id": "region-test",
            "title": "Test region (synthetic)",
            "version": "1.0.0",
            "extends": "hl7-italia-base",
            "confirmed_by": "Test FSE team, 2026-12-04",
            "identifiers": {
                "codice_fiscale": {"uri": "http://hl7.it/sid/codiceFiscale", "status": "confirmed"}
            },
            "code_systems": {
                "ICD9CM": [{"uri": NATIONAL_ICD9, "status": "confirmed"}],
                "AIC": [{"uri": "urn:oid:2.16.840.1.113883.2.9.6.1.5", "status": "confirmed"}],
            },
        },
    )


def test_base_profile_lists_what_needs_confirming() -> None:
    profile = load_profile()
    assert profile.id == "hl7-italia-base"
    assert profile.unconfirmed() == [
        "identifiers.codice_fiscale",
        "code_systems.AIC[urn:oid:2.16.840.1.113883.2.9.6.1.5]",
    ]
    assert profile.identifier_uri("codice_fiscale") == "http://hl7.it/sid/codiceFiscale"


def test_regional_profile_extends_base_and_adds_aliases(tmp_path: Path) -> None:
    profile = load_profile(confirmed_region(tmp_path))
    assert profile.unconfirmed() == []
    terminology = profile.terminology()
    # The national alias and the international URI both map to ICD-9-CM.
    assert terminology.system_for(NATIONAL_ICD9) is CodeSystem.ICD9CM
    assert terminology.system_for("http://hl7.org/fhir/sid/icd-9-cm") is CodeSystem.ICD9CM
    coded = terminology.from_coding({"system": NATIONAL_ICD9, "code": "401.9", "display": "x"})
    assert coded is not None
    assert coded.label_en == "Essential hypertension, unspecified"


def test_one_uri_cannot_map_to_two_systems(tmp_path: Path) -> None:
    path = write(
        tmp_path,
        {
            "id": "region-bad",
            "title": "Bad",
            "version": "1.0.0",
            "code_systems": {
                "ATC": [{"uri": "http://example.invalid/cs", "status": "confirmed"}],
                "AIC": [{"uri": "http://example.invalid/cs", "status": "confirmed"}],
            },
        },
    )
    with pytest.raises(ValueError, match="two systems"):
        load_profile(path).terminology()


def test_unknown_base_refused(tmp_path: Path) -> None:
    path = write(
        tmp_path,
        {"id": "region-x", "title": "Region X", "version": "1.0.0", "extends": "nope-base"},
    )
    with pytest.raises(ValueError, match="unknown base"):
        load_profile(path)


async def test_prod_refuses_unconfirmed_profile() -> None:
    settings = make_settings(**prod_overrides())
    with pytest.raises(UnsafeProfileError, match="codice_fiscale"):
        create_app(settings, audit_store=InMemoryAuditStore())


async def test_prod_accepts_confirmed_profile(tmp_path: Path) -> None:
    settings = make_settings(
        **prod_overrides(), profile=ProfileSettings(path=confirmed_region(tmp_path))
    )
    assert settings.env is Environment.PROD
    _, deps = create_app(settings, audit_store=InMemoryAuditStore())
    await deps.fhir.aclose()
    assert deps.runtime.profile.id == "region-test"


def test_probe_reports_uris_and_counts_never_values() -> None:
    bundles = load_fixture("clinical_bundles.json")
    resources = {
        rtype: [e["resource"] for e in bundle["entry"] if e["resource"]["resourceType"] == rtype]
        for rtype, bundle in bundles.items()
    }
    resources["Consent"] = [
        {
            "resourceType": "Consent",
            "status": "active",
            "provision": {"type": "permit", "provision": [{"type": "deny", "data": [{}]}]},
        }
    ]
    report = summarise(resources, load_profile())
    dumped = json.dumps(report)
    assert report["patient_identifier_systems"]["http://hl7.it/sid/codiceFiscale"] == {
        "count": 1,
        "is_profile_codice_fiscale": True,
    }
    assert (
        report["coding_systems"]["Condition.code"]["http://snomed.info/sct"]["status"]
        == "confirmed"
    )
    assert "status=active | provision.type=permit | nested deny by data" in report["consent_shapes"]
    for leaked in (CODICE_FISCALE, "Rossitest", "44054006", "401.9", "test-patient-001"):
        assert leaked not in dumped
    assert FIXTURES.exists()
