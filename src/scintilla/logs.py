"""Logging hardening (ARCHITECTURE.md §6.9).

Two layers, both installed by create_app (never at import):

1. httpx/httpcore log every request URL at INFO, and FHIR search URLs carry
   patient ids, so those loggers are raised to WARNING.
2. A redacting LogRecord factory scrubs every record from every logger before
   any handler sees it: codici fiscali, bearer and JWT tokens, FHIR patient
   references, patient/subject query parameters and e-mail addresses. This is a
   second line of defence; code must still never log PHI in the first place.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable
from typing import Any

# Third-party loggers that can emit URLs, headers or payloads below WARNING.
_NOISY_LOGGERS = ("httpx", "httpcore", "hpack")

REDACTED = "[redacted]"

_PATTERNS: tuple[re.Pattern[str], ...] = (
    # Codice fiscale (also fake TST-prefixed ones), case-insensitive.
    re.compile(
        r"\b[A-Z]{6}[0-9LMNPQRSTUV]{2}[ABCDEHLMPRST][0-9LMNPQRSTUV]{2}[A-Z][0-9LMNPQRSTUV]{3}[A-Z]\b",
        re.IGNORECASE,
    ),
    # Bearer / Basic credentials in headers or messages.
    re.compile(r"(?i)\b(bearer|basic)\s+[A-Za-z0-9._~+/=-]{8,}"),
    # Compact JWS/JWT.
    re.compile(r"\beyJ[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]*"),
    # FHIR patient-centred references.
    re.compile(r"\b(Patient|Person|RelatedPerson)/[A-Za-z0-9\-.]{1,64}"),
    # Patient-identifying search parameters in URLs.
    re.compile(r"(?i)\b(patient|subject|identifier|_id)=[^&\s\"']+"),
    # E-mail addresses.
    re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),
)

# Attributes every LogRecord has; anything else came from `extra=`.
_STANDARD_ATTRS = frozenset(vars(logging.makeLogRecord({}))) | {"message", "asctime"}

_installed = False


def redact(text: str) -> str:
    for pattern in _PATTERNS:
        text = pattern.sub(REDACTED, text)
    return text


def _redact_value(value: Any) -> Any:
    if isinstance(value, str):
        return redact(value)
    if isinstance(value, list | tuple):
        return type(value)(_redact_value(v) for v in value)
    if isinstance(value, dict):
        return {k: _redact_value(v) for k, v in value.items()}
    return value


def install_redaction() -> None:
    """Wrap the LogRecord factory so every record is scrubbed. Idempotent."""
    global _installed
    if _installed:
        return
    previous: Callable[..., logging.LogRecord] = logging.getLogRecordFactory()

    def factory(*args: Any, **kwargs: Any) -> logging.LogRecord:
        record = previous(*args, **kwargs)
        try:
            message = record.getMessage()
        except Exception:  # noqa: BLE001 - a broken format string must not leak args
            message = str(record.msg)
        record.msg = redact(message)
        record.args = None
        if record.exc_info and not record.exc_text:
            # Render now and redact: formatters reuse exc_text instead of
            # formatting the exception (and its message) again.
            record.exc_text = logging.Formatter().formatException(record.exc_info)
        if record.exc_text:
            record.exc_text = redact(record.exc_text)
            # Drop the raw exception: its args may hold identifiers, and some
            # handlers serialize it. Standard formatters still print exc_text.
            record.exc_info = None
        if record.stack_info:
            record.stack_info = redact(record.stack_info)
        return record

    # `extra=` fields are attached by Logger.makeRecord after the factory runs,
    # so they are scrubbed in a wrapper around it.
    original_make_record = logging.Logger.makeRecord

    def make_record(self: logging.Logger, *args: Any, **kwargs: Any) -> logging.LogRecord:
        record = original_make_record(self, *args, **kwargs)
        for key, value in list(vars(record).items()):
            if key not in _STANDARD_ATTRS:
                setattr(record, key, _redact_value(value))
        return record

    logging.setLogRecordFactory(factory)
    logging.Logger.makeRecord = make_record  # type: ignore[method-assign]
    _installed = True


def harden_third_party_loggers() -> None:
    for name in _NOISY_LOGGERS:
        logger = logging.getLogger(name)
        if logger.level < logging.WARNING:
            logger.setLevel(logging.WARNING)
    install_redaction()
