"""Internal exceptions.

Each carries a ReasonCode only. Messages never include arguments, identifiers
or upstream payloads, so an exception can be logged or surfaced safely.
"""

from __future__ import annotations

from scintilla.policy.models import ReasonCode


class ScintillaError(Exception):
    reason: ReasonCode = ReasonCode.INTERNAL_ERROR

    def __init__(self, reason: ReasonCode | None = None) -> None:
        if reason is not None:
            self.reason = reason
        super().__init__(self.reason.value)


class PolicyDenied(ScintillaError):
    pass


class InvalidInput(ScintillaError):
    reason = ReasonCode.INVALID_INPUT


class AuditUnavailable(ScintillaError):
    reason = ReasonCode.AUDIT_UNAVAILABLE


class UpstreamError(ScintillaError):
    reason = ReasonCode.UPSTREAM_ERROR


class Unauthenticated(ScintillaError):
    reason = ReasonCode.UNAUTHENTICATED
