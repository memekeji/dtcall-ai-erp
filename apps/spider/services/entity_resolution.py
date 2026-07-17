from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime
from enum import StrEnum
from typing import Any, Mapping
from urllib.parse import urlsplit

from apps.spider.models import EnterpriseProfile


AUTO_MERGE_THRESHOLD = 0.85

_COMPANY_PUNCTUATION = re.compile(r"[\s\-—_·•,，.。()（）\[\]【】]+")
_TEXT_PUNCTUATION = re.compile(r"[\s\-—_·•,，.。()（）\[\]【】]+")
_DATE_PARTS = re.compile(r"(?<!\d)(\d{4})\D+(\d{1,2})\D+(\d{1,2})(?!\d)")


class ResolutionStatus(StrEnum):
    MATCHED = "matched"
    REVIEW = "review"
    NEW = "new"


@dataclass(frozen=True)
class ResolutionResult:
    status: ResolutionStatus
    profile: EnterpriseProfile | None
    score: float
    reason: str
    hard_conflict: bool = False


def normalize_company_name(value: Any) -> str:
    return _COMPANY_PUNCTUATION.sub("", str(value or "")).casefold()


def normalize_credit_code(value: Any) -> str:
    return re.sub(r"[^0-9A-Za-z]", "", str(value or "")).upper()


def normalize_text(value: Any) -> str:
    return _TEXT_PUNCTUATION.sub("", str(value or "")).casefold()


def normalize_domain(value: Any) -> str:
    rendered = str(value or "").strip()
    if not rendered:
        return ""
    parsed = urlsplit(rendered if "://" in rendered else f"//{rendered}")
    hostname = (parsed.hostname or parsed.path.split("/", 1)[0]).rstrip(".")
    hostname = hostname.casefold()
    return hostname[4:] if hostname.startswith("www.") else hostname


def normalize_phone(value: Any) -> str:
    rendered = str(value or "").strip()
    if not rendered:
        return ""
    digits = re.sub(r"\D", "", rendered)
    if digits.startswith("0086") and len(digits) > 11:
        digits = digits[4:]
    elif digits.startswith("86") and len(digits) > 11:
        digits = digits[2:]
    return digits


def normalize_date(value: Any) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    rendered = str(value or "").strip()
    match = _DATE_PARTS.search(rendered)
    if not match:
        return None
    try:
        return date(*(int(part) for part in match.groups()))
    except ValueError:
        return None


def normalize_field_value(field_name: str, value: Any) -> Any:
    if field_name in {"enterprise_name", "company_name", "name"}:
        return normalize_company_name(value)
    if field_name == "unified_credit_code":
        return normalize_credit_code(value)
    if field_name in {"filing_domain", "domain", "website_domain"}:
        return normalize_domain(value)
    if field_name in {"phone", "contact_phone"}:
        return normalize_phone(value)
    if field_name.endswith("_date") or field_name in {
        "valid_from",
        "valid_until",
    }:
        return normalize_date(value)
    if field_name in {
        "registered_address",
        "address",
        "operating_address",
        "legal_person",
        "legal_representative",
    }:
        return normalize_text(value)
    return str(value or "").strip()


def _identity_value(identity: Mapping[str, Any], *field_names: str) -> Any:
    for field_name in field_names:
        value = identity.get(field_name)
        if value not in (None, ""):
            return value
    return ""


def _profile_score(
    profile: EnterpriseProfile, identity: Mapping[str, Any]
) -> float:
    incoming_name = normalize_company_name(
        _identity_value(identity, "enterprise_name", "company_name", "name")
    )
    incoming_address = normalize_text(
        _identity_value(identity, "registered_address", "address")
    )
    incoming_legal_person = normalize_text(
        _identity_value(identity, "legal_person", "legal_representative")
    )
    incoming_domain = normalize_domain(
        _identity_value(identity, "filing_domain", "domain", "website_domain")
    )

    profile_name = normalize_company_name(
        profile.normalized_name or profile.name
    )
    score = 0.0
    if incoming_name and incoming_name == profile_name:
        score += 0.5
    if incoming_address and incoming_address == normalize_text(
        profile.registered_address
    ):
        score += 0.3
    if incoming_legal_person and incoming_legal_person == normalize_text(
        profile.legal_person
    ):
        score += 0.2
    if incoming_domain and incoming_domain == normalize_domain(
        profile.filing_domain
    ):
        score = min(1.0, score + 0.1)
    return round(score, 4)


def resolve_enterprise(
    identity: Mapping[str, Any],
    *,
    threshold: float = AUTO_MERGE_THRESHOLD,
    queryset=None,
) -> ResolutionResult:
    profiles = list(
        queryset if queryset is not None else EnterpriseProfile.objects.all()
    )
    incoming_code = normalize_credit_code(identity.get("unified_credit_code"))

    if incoming_code:
        for profile in profiles:
            if (
                normalize_credit_code(profile.unified_credit_code)
                == incoming_code
            ):
                return ResolutionResult(
                    status=ResolutionStatus.MATCHED,
                    profile=profile,
                    score=1.0,
                    reason="credit_code_exact",
                )

    scored = sorted(
        ((_profile_score(profile, identity), profile) for profile in profiles),
        key=lambda item: (-item[0], item[1].pk),
    )
    best_score, best_profile = scored[0] if scored else (0.0, None)

    conflicting_profiles = [
        profile
        for score, profile in scored
        if score > 0
        and incoming_code
        and normalize_credit_code(profile.unified_credit_code)
        and normalize_credit_code(profile.unified_credit_code) != incoming_code
    ]
    if conflicting_profiles:
        conflict = conflicting_profiles[0]
        return ResolutionResult(
            status=ResolutionStatus.REVIEW,
            profile=None,
            score=_profile_score(conflict, identity),
            reason="credit_code_conflict",
            hard_conflict=True,
        )

    if best_profile is not None and best_score >= threshold:
        return ResolutionResult(
            status=ResolutionStatus.MATCHED,
            profile=best_profile,
            score=best_score,
            reason="identity_score_threshold",
        )
    if best_score > 0:
        return ResolutionResult(
            status=ResolutionStatus.REVIEW,
            profile=None,
            score=best_score,
            reason="score_below_threshold",
        )
    return ResolutionResult(
        status=ResolutionStatus.NEW,
        profile=None,
        score=0.0,
        reason="no_existing_identity",
    )
