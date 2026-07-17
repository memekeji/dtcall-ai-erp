from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Iterable

from django.conf import settings
from django.utils import timezone as django_timezone

from apps.spider.connectors.base import FieldCandidate
from apps.spider.models import EnterpriseProfile, FieldEvidence, SourceDocument

from .entity_resolution import (
    normalize_company_name,
    normalize_credit_code,
    normalize_date,
    normalize_domain,
    normalize_field_value,
    normalize_phone,
)


SOURCE_AUTHORITY = {
    "registry-public": 100,
    "registry": 100,
    "icp-public": 90,
    "tender-public": 80,
    "recruitment-public": 70,
    "website": 60,
}
DEFAULT_SOURCE_AUTHORITY = 50

PROFILE_FIELD_ALIASES = {
    "enterprise_name": "name",
    "company_name": "name",
    "legal_representative": "legal_person",
    "address": "registered_address",
    "domain": "filing_domain",
    "website_domain": "filing_domain",
}
PROFILE_FIELDS = {
    field.name for field in EnterpriseProfile._meta.fields if field.editable
}


def source_authority(source_key: str) -> int:
    return SOURCE_AUTHORITY.get(
        (source_key or "").strip().casefold(), DEFAULT_SOURCE_AUTHORITY
    )


def canonical_field_name(field_name: str) -> str:
    normalized = (field_name or "").strip()
    return PROFILE_FIELD_ALIASES.get(normalized, normalized)


def _confidence(value: float | None) -> Decimal:
    if value is None:
        return Decimal("0")
    return max(Decimal("0"), min(Decimal("1"), Decimal(str(value))))


def _database_datetime(value: datetime) -> datetime:
    if settings.USE_TZ and django_timezone.is_naive(value):
        return django_timezone.make_aware(
            value,
            django_timezone.get_default_timezone(),
        )
    if not settings.USE_TZ and django_timezone.is_aware(value):
        return django_timezone.make_naive(
            value,
            django_timezone.get_default_timezone(),
        )
    return value


def _display_value(field_name: str, value: Any) -> str:
    canonical_name = canonical_field_name(field_name)
    if canonical_name == "unified_credit_code":
        return normalize_credit_code(value)
    if canonical_name == "filing_domain":
        return normalize_domain(value)
    if canonical_name in {"phone", "contact_phone"}:
        return normalize_phone(value)
    if canonical_name.endswith("_date") or canonical_name in {
        "valid_from",
        "valid_until",
    }:
        normalized = normalize_date(value)
        if normalized:
            return normalized.isoformat()
        return str(value or "").strip()
    return str(value or "").strip()


def _comparable_value(evidence: FieldEvidence) -> Any:
    return normalize_field_value(evidence.field_name, evidence.field_value)


def _rank(
    evidence: FieldEvidence,
) -> tuple[int, datetime, Decimal, str, str]:
    observed_at = evidence.observed_at
    if observed_at.tzinfo is None:
        observed_at = observed_at.replace(tzinfo=timezone.utc)
    comparable_value = _comparable_value(evidence)
    if isinstance(comparable_value, datetime):
        comparable_value = comparable_value.isoformat()
    else:
        comparable_value = str(comparable_value)
    return (
        source_authority(evidence.document.source_key),
        observed_at,
        evidence.confidence,
        evidence.document.identity_hash,
        comparable_value,
    )


def store_field_evidence(
    profile: EnterpriseProfile,
    document: SourceDocument,
    candidate: FieldCandidate,
) -> FieldEvidence:
    field_name = canonical_field_name(candidate.field_name)
    field_value = _display_value(field_name, candidate.value)
    evidence, _ = FieldEvidence.objects.get_or_create(
        profile=profile,
        document=document,
        field_name=field_name,
        field_value=field_value,
        defaults={
            "evidence_snippet": candidate.evidence_snippet,
            "confidence": _confidence(candidate.confidence),
            "observed_at": _database_datetime(candidate.observed_at),
            "is_current": False,
            "is_conflicting": False,
        },
    )
    return evidence


def _profile_value(field_name: str, value: str) -> Any:
    if field_name.endswith("_date"):
        return normalize_date(value)
    if field_name == "unified_credit_code":
        return normalize_credit_code(value) or None
    if field_name == "filing_domain":
        return normalize_domain(value)
    return value


def fuse_profile_fields(
    profile: EnterpriseProfile,
    field_names: Iterable[str],
) -> tuple[str, ...]:
    changed_fields = []
    conflicts = []
    canonical_fields = {canonical_field_name(name) for name in field_names}
    for field_name in sorted(canonical_fields):
        evidences = list(
            FieldEvidence.objects.select_related("document").filter(
                profile=profile,
                field_name=field_name,
            )
        )
        if not evidences:
            continue
        values = {_comparable_value(evidence) for evidence in evidences}
        is_conflicting = len(values) > 1
        if is_conflicting:
            conflicts.append(field_name)
        winner = max(evidences, key=_rank)
        for evidence in evidences:
            should_be_current = evidence.pk == winner.pk
            if (
                evidence.is_current != should_be_current
                or evidence.is_conflicting != is_conflicting
            ):
                FieldEvidence.objects.filter(pk=evidence.pk).update(
                    is_current=should_be_current,
                    is_conflicting=is_conflicting,
                )

        if field_name not in PROFILE_FIELDS:
            continue
        winning_value = _profile_value(field_name, winner.field_value)
        if getattr(profile, field_name) != winning_value:
            setattr(profile, field_name, winning_value)
            changed_fields.append(field_name)
        if field_name == "name":
            normalized_name = normalize_company_name(winner.field_value)
            if profile.normalized_name != normalized_name:
                profile.normalized_name = normalized_name
                changed_fields.append("normalized_name")

    if changed_fields:
        profile.save(update_fields=set(changed_fields) | {"updated_at"})
    return tuple(conflicts)


def fuse_field(
    profile: EnterpriseProfile,
    document: SourceDocument,
    candidate: FieldCandidate,
) -> FieldEvidence:
    evidence = store_field_evidence(profile, document, candidate)
    fuse_profile_fields(profile, (candidate.field_name,))
    evidence.refresh_from_db()
    return evidence
