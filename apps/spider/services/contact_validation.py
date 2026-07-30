from __future__ import annotations

import re
from dataclasses import dataclass

import tldextract

_DOMAIN_EXTRACTOR = tldextract.TLDExtract(
    suffix_list_urls=(),
    include_psl_private_domains=True,
)
EMAIL_PATTERN = re.compile(
    r"^[a-z0-9.!#$%&'*+/=?^_`{|}~-]+@"
    r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+"
    r"[a-z]{2,63}$",
    re.IGNORECASE,
)
MOBILE_PATTERN = re.compile(r"^(?:\+?86)?1[3-9]\d{9}$")
LANDLINE_PATTERN = re.compile(r"^(?:\+?86)?0\d{2,3}\d{7,8}(?:\d{1,6})?$")
SERVICE_PHONE_PATTERN = re.compile(r"^(?:400|800)\d{7}$")


@dataclass(frozen=True)
class ContactValidationResult:
    normalized_value: str
    status: str
    reason: str = ""


def registrable_domain(hostname: str) -> str:
    normalized = hostname.strip().strip(".").casefold()
    extracted = _DOMAIN_EXTRACTOR(normalized)
    if extracted.domain and extracted.suffix:
        return f"{extracted.domain}.{extracted.suffix}"
    return normalized


def validate_email(
    value: str,
    website_domain: str | None = None,
) -> ContactValidationResult:
    normalized = (value or "").strip().casefold()
    local_part = normalized.partition("@")[0]
    if (
        not EMAIL_PATTERN.fullmatch(normalized)
        or len(local_part) > 64
        or local_part.startswith(".")
        or local_part.endswith(".")
        or ".." in local_part
    ):
        return ContactValidationResult(
            normalized_value=normalized,
            status="invalid",
            reason="invalid email syntax",
        )

    if not website_domain:
        return ContactValidationResult(
            normalized_value=normalized,
            status="unverified",
            reason="website domain unavailable",
        )

    email_domain = normalized.rsplit("@", 1)[1]
    if registrable_domain(email_domain) == registrable_domain(website_domain):
        return ContactValidationResult(
            normalized_value=normalized,
            status="verified",
            reason="email domain matches website domain",
        )
    return ContactValidationResult(
        normalized_value=normalized,
        status="unverified",
        reason="email domain differs from website domain",
    )


def validate_cn_phone(value: str) -> ContactValidationResult:
    raw = (value or "").strip()
    has_international_prefix = raw.startswith("+")
    digits = re.sub(r"\D", "", raw)
    if digits.startswith("0086"):
        digits = digits[4:]
        has_international_prefix = True
    elif digits.startswith("86") and len(digits) > 11:
        digits = digits[2:]
        has_international_prefix = True

    normalized = f"+86{digits}" if has_international_prefix else digits
    comparable = normalized.replace("+", "")
    if (
        MOBILE_PATTERN.fullmatch(normalized)
        or LANDLINE_PATTERN.fullmatch(normalized)
        or SERVICE_PHONE_PATTERN.fullmatch(comparable)
    ):
        return ContactValidationResult(
            normalized_value=normalized,
            status="verified",
            reason="recognized Chinese business phone format",
        )
    return ContactValidationResult(
        normalized_value=normalized,
        status="unverified" if normalized else "invalid",
        reason="phone format could not be confirmed",
    )


__all__ = (
    "ContactValidationResult",
    "registrable_domain",
    "validate_cn_phone",
    "validate_email",
)
