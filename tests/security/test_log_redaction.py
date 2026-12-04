"""Log redaction is a second line of defence (ARCHITECTURE.md §6.9)."""

from __future__ import annotations

import base64
import json
import logging

import pytest

from scintilla.logs import REDACTED, install_redaction, redact


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


# Built at runtime from obviously fake parts, so no token-shaped literal sits in
# the repo for secret scanners to flag (AGENTS.md rule 18).
FAKE_JWT = ".".join(
    [
        _b64(json.dumps({"alg": "none", "typ": "JWT"}).encode()),
        _b64(json.dumps({"sub": "test-user"}).encode()),
        _b64(b"not-a-real-signature"),
    ]
)


@pytest.mark.parametrize(
    "raw",
    [
        "lookup for TSTRSS80A01H501X failed",
        "lookup for tstrss80a01h501x failed",
        "Authorization: Bearer opaque-test-token-123",
        f"token {FAKE_JWT} rejected",
        "GET /fhir/Observation?patient=test-patient-001&code=4548-4",
        "resolved Patient/test-patient-001",
        "notify mario.rossitest@example.invalid",
        "identifier=http://hl7.it/sid/codiceFiscale|TSTRSS80A01H501X",
    ],
)
def test_sensitive_values_are_redacted(raw: str) -> None:
    out = redact(raw)
    assert REDACTED in out
    for secret in (
        "TSTRSS80A01H501X",
        "tstrss80a01h501x",
        "opaque-test-token-123",
        FAKE_JWT,
        "test-patient-001",
        "mario.rossitest",
    ):
        assert secret not in out


def test_safe_text_is_untouched() -> None:
    text = "policy decision tool=get_lab_history allow=False reason=role_not_allowed"
    assert redact(text) == text


def test_records_from_any_logger_are_scrubbed(caplog: pytest.LogCaptureFixture) -> None:
    install_redaction()
    caplog.set_level(logging.DEBUG)
    log = logging.getLogger("some.third.party")
    log.info("fetched %s for %s", "Patient/test-patient-001", "TSTRSS80A01H501X")
    log.warning("extra fields", extra={"url": "/fhir/Condition?subject=Patient/x1", "n": 3})
    try:
        raise ValueError("bad id TSTRSS80A01H501X")
    except ValueError:
        log.exception("failure")

    text = caplog.text + "".join(str(vars(r)) for r in caplog.records)
    assert "test-patient-001" not in text
    assert "TSTRSS80A01H501X" not in text
    assert "Patient/x1" not in text
    assert caplog.records[1].n == 3


def test_install_is_idempotent() -> None:
    install_redaction()
    factory = logging.getLogRecordFactory()
    install_redaction()
    assert logging.getLogRecordFactory() is factory
