"""Logging hardening (ARCHITECTURE.md §6.9).

httpx logs every request URL at INFO. FHIR search URLs carry patient ids, so
those loggers are raised to WARNING. Called from create_app, not at import.
"""

from __future__ import annotations

import logging

# Third-party loggers that can emit URLs, headers or payloads below WARNING.
_NOISY_LOGGERS = ("httpx", "httpcore", "hpack")


def harden_third_party_loggers() -> None:
    for name in _NOISY_LOGGERS:
        logger = logging.getLogger(name)
        if logger.level < logging.WARNING:
            logger.setLevel(logging.WARNING)
