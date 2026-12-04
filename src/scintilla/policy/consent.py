"""FHIR Consent evaluation with FSE 2.0 semantics (ADR-0010).

Maps the Italian FSE choices onto FHIR R4 ``Consent``:

- **Opposition / revoked consultation**: an active Consent whose top-level
  provision is ``deny``. It blocks the purposes in ``provision.purpose``, or
  every purpose when none is listed.
- **Oscuramento** (obscuring): ``deny`` provisions nested under a ``permit``
  that name specific resources (``data.reference``), codes (``code``) or
  confidentiality labels (``securityLabel``). Matching items are dropped from
  results without any marker, so the obscuring itself stays invisible.
- **Explicit consultation consent** (opt-in mode): treatment access needs an
  active ``permit`` Consent whose category matches the configured FSE
  consultation code.

Only consents in effect today count (``provision.period``). Anything that can't
be evaluated with certainty is a denial.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from typing import Any

from scintilla.config import ConsentSettings
from scintilla.fhir.access import as_dict, as_list
from scintilla.policy.models import PurposeOfUse

ACT_REASON = "http://terminology.hl7.org/CodeSystem/v3-ActReason"

# HL7 v3 ActReason codes that express each Scintilla purpose of use.
PURPOSE_CODES: dict[PurposeOfUse, frozenset[str]] = {
    PurposeOfUse.TREAT: frozenset({"TREAT", "ETREAT", "CAREMGT"}),
    PurposeOfUse.QUALITY: frozenset({"HQUALIMP", "HOPERAT"}),
    PurposeOfUse.RESEARCH: frozenset({"HRESCH", "CLINTRCH"}),
}


class ConsentError(Exception):
    """A Consent that can't be evaluated safely."""


@dataclass(frozen=True, slots=True)
class ConsentResult:
    permitted: bool
    # Items to drop from results (oscuramento). Formats: "Type/id",
    # "system|code", "system|code" for security labels.
    obscured_refs: frozenset[str] = field(default_factory=frozenset)
    obscured_codes: frozenset[str] = field(default_factory=frozenset)
    obscured_labels: frozenset[str] = field(default_factory=frozenset)


def evaluate(
    consents: list[dict[str, Any]],
    purpose: PurposeOfUse,
    settings: ConsentSettings,
    today: date | None = None,
) -> ConsentResult:
    today = today or datetime.now(UTC).date()
    in_effect = [c for c in consents if _in_effect(c, today)]

    for consent in in_effect:
        provision = as_dict(consent.get("provision"))
        if provision.get("type") == "deny" and _covers_purpose(provision, purpose):
            return ConsentResult(permitted=False)

    needs_permit = settings.mode == "opt_in" and purpose is PurposeOfUse.TREAT
    if needs_permit and not any(_is_consultation_permit(c, settings) for c in in_effect):
        return ConsentResult(permitted=False)

    refs: set[str] = set()
    codes: set[str] = set()
    labels: set[str] = set()
    for consent in in_effect:
        top = as_dict(consent.get("provision"))
        for nested in _nested(top):
            if nested.get("type") != "deny" or not _covers_purpose(nested, purpose):
                continue
            if not _period_ok(as_dict(nested.get("period")), today):
                continue
            found = _collect(nested, refs, codes, labels)
            if not found:
                # A nested deny that names nothing to obscure would deny
                # everything under this consent: treat it as an opposition.
                return ConsentResult(permitted=False)
    return ConsentResult(
        permitted=True,
        obscured_refs=frozenset(refs),
        obscured_codes=frozenset(codes),
        obscured_labels=frozenset(labels),
    )


def _in_effect(consent: dict[str, Any], today: date) -> bool:
    if consent.get("status") != "active":
        return False
    return _period_ok(as_dict(as_dict(consent.get("provision")).get("period")), today)


def _period_ok(period: dict[str, Any], today: date) -> bool:
    start = _date(period.get("start"))
    end = _date(period.get("end"))
    if period.get("start") is not None and start is None:
        raise ConsentError("unparseable period start")
    if period.get("end") is not None and end is None:
        raise ConsentError("unparseable period end")
    return (start is None or start <= today) and (end is None or today <= end)


def _date(value: object) -> date | None:
    if not isinstance(value, str):
        return None
    try:
        if len(value) == 10:
            return date.fromisoformat(value)
        return datetime.fromisoformat(value.replace("Z", "+00:00")).date()
    except ValueError:
        return None


def _covers_purpose(provision: dict[str, Any], purpose: PurposeOfUse) -> bool:
    purposes = as_list(provision.get("purpose"))
    if not purposes:
        return True
    wanted = PURPOSE_CODES[purpose]
    return any(
        as_dict(p).get("system") == ACT_REASON and as_dict(p).get("code") in wanted
        for p in purposes
    )


def _is_consultation_permit(consent: dict[str, Any], settings: ConsentSettings) -> bool:
    if as_dict(consent.get("provision")).get("type") != "permit":
        return False
    for category in as_list(consent.get("category")):
        for coding in as_list(as_dict(category).get("coding")):
            coding = as_dict(coding)
            if (
                coding.get("system") == settings.consultation_system
                and coding.get("code") == settings.consultation_code
            ):
                return True
    return False


def _nested(provision: dict[str, Any]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for child in as_list(provision.get("provision")):
        child = as_dict(child)
        out.append(child)
        out.extend(_nested(child))
    return out


def _collect(provision: dict[str, Any], refs: set[str], codes: set[str], labels: set[str]) -> bool:
    found = False
    for item in as_list(provision.get("data")):
        ref = as_dict(as_dict(item).get("reference")).get("reference")
        if isinstance(ref, str) and "/" in ref:
            refs.add(ref)
            found = True
    for concept in as_list(provision.get("code")):
        for coding in as_list(as_dict(concept).get("coding")):
            coding = as_dict(coding)
            if isinstance(coding.get("system"), str) and isinstance(coding.get("code"), str):
                codes.add(f"{coding['system']}|{coding['code']}")
                found = True
    for label in as_list(provision.get("securityLabel")):
        label = as_dict(label)
        if isinstance(label.get("system"), str) and isinstance(label.get("code"), str):
            labels.add(f"{label['system']}|{label['code']}")
            found = True
    return found
