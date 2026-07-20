from __future__ import annotations

import math
import re
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any, Iterable

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone as django_timezone

from apps.spider.connectors.base import FieldCandidate, InvalidSourceData
from apps.spider.models import EnterpriseProfile, FieldEvidence, SourceDocument

from .entity_resolution import (
    normalize_company_name,
    normalize_credit_code,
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
_CONFIDENCE_FIELD = FieldEvidence._meta.get_field("confidence")
_CONFIDENCE_QUANTUM = Decimal(1).scaleb(-_CONFIDENCE_FIELD.decimal_places)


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
    if isinstance(value, bool) or not isinstance(value, (int, float, Decimal)):
        raise InvalidSourceData("candidate confidence must be numeric")
    try:
        is_valid = math.isfinite(value) and 0 <= value <= 1
    except (InvalidOperation, OverflowError, TypeError, ValueError):
        is_valid = False
    if not is_valid:
        raise InvalidSourceData("candidate confidence must be between 0 and 1")
    return Decimal(str(value))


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
        if isinstance(value, datetime):
            return value.date().isoformat()
        if isinstance(value, date):
            return value.isoformat()
        return str("" if value is None else value).strip()
    return str("" if value is None else value).strip()


def _stored_confidence(value: float | Decimal | None) -> Decimal:
    return _confidence(value).quantize(
        _CONFIDENCE_QUANTUM,
        context=_CONFIDENCE_FIELD.context,
    )


def _field_value_rank(
    field_name: str,
    value: Any,
    confidence: float | Decimal | None,
) -> tuple[Decimal, str, str]:
    canonical_name = canonical_field_name(field_name)
    display_value = _display_value(canonical_name, value)
    comparable_value = normalize_field_value(canonical_name, display_value)
    if isinstance(comparable_value, datetime):
        comparable_value = comparable_value.isoformat()
    else:
        comparable_value = str(comparable_value)
    return (
        _stored_confidence(confidence),
        comparable_value,
        display_value,
    )


def _comparable_value(evidence: FieldEvidence) -> Any:
    return normalize_field_value(evidence.field_name, evidence.field_value)


def _rank(
    evidence: FieldEvidence,
) -> tuple[int, datetime, Decimal, str, str, str]:
    observed_at = evidence.observed_at
    if observed_at.tzinfo is None:
        observed_at = observed_at.replace(tzinfo=timezone.utc)
    confidence, comparable_value, display_value = _field_value_rank(
        evidence.field_name,
        evidence.field_value,
        evidence.confidence,
    )
    return (
        source_authority(evidence.document.source_key),
        observed_at,
        confidence,
        evidence.document.identity_hash,
        comparable_value,
        display_value,
    )


def store_field_evidence(
    profile: EnterpriseProfile,
    document: SourceDocument,
    candidate: FieldCandidate,
) -> FieldEvidence:
    field_name = canonical_field_name(candidate.field_name)
    field_value = _display_value(field_name, candidate.value)
    field_value_hash = FieldEvidence.build_field_value_hash(field_value)
    evidence, _ = FieldEvidence.objects.get_or_create(
        profile=profile,
        document=document,
        field_name=field_name,
        field_value_hash=field_value_hash,
        defaults={
            "field_value": field_value,
            "evidence_snippet": candidate.evidence_snippet,
            "confidence": _stored_confidence(candidate.confidence),
            "observed_at": _database_datetime(candidate.observed_at),
            "is_current": False,
            "is_conflicting": False,
        },
    )
    return evidence


_INVALID_PROFILE_VALUE = object()


def _profile_value(field_name: str, value: str) -> Any:
    if value == "":
        return _INVALID_PROFILE_VALUE
    if field_name == "unified_credit_code":
        return normalize_credit_code(value) or None
    if field_name == "filing_domain":
        return normalize_domain(value)
    try:
        field = EnterpriseProfile._meta.get_field(field_name)
    except models.FieldDoesNotExist:
        return value

    try:
        if isinstance(field, models.DateField):
            converted = field.to_python(value)
        elif isinstance(field, models.PositiveIntegerField):
            if not re.fullmatch(r"\+?\d+", value):
                return _INVALID_PROFILE_VALUE
            converted = int(value)
        elif isinstance(field, models.DecimalField):
            converted = Decimal(value)
            if not converted.is_finite():
                return _INVALID_PROFILE_VALUE
        elif isinstance(field, models.BooleanField):
            rendered = value.strip().casefold()
            if rendered in {"true", "1"}:
                converted = True
            elif rendered in {"false", "0"}:
                converted = False
            else:
                return _INVALID_PROFILE_VALUE
        else:
            converted = field.to_python(value)
        field.run_validators(converted)
    except (InvalidOperation, TypeError, ValueError, ValidationError):
        return _INVALID_PROFILE_VALUE
    return converted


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
        converted_values = {
            evidence.pk: _profile_value(field_name, evidence.field_value)
            for evidence in evidences
        }
        valid_evidences = [
            evidence
            for evidence in evidences
            if converted_values[evidence.pk] is not _INVALID_PROFILE_VALUE
        ]
        winner = max(valid_evidences, key=_rank) if valid_evidences else None
        for evidence in evidences:
            should_be_current = winner is not None and evidence.pk == winner.pk
            if (
                evidence.is_current != should_be_current
                or evidence.is_conflicting != is_conflicting
            ):
                FieldEvidence.objects.filter(pk=evidence.pk).update(
                    is_current=should_be_current,
                    is_conflicting=is_conflicting,
                )

        if field_name not in PROFILE_FIELDS or winner is None:
            continue
        winning_value = converted_values[winner.pk]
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
