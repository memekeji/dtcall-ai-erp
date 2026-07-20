from __future__ import annotations

import hashlib
import hmac
import math
import re
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from types import MappingProxyType
from typing import Any, Iterable, Mapping

from django.conf import settings
from django.db import models, transaction
from django.utils import timezone

from apps.spider.connectors.base import (
    FetchedDocument,
    FieldCandidate,
    InvalidSourceData,
)
from apps.spider.models import (
    EnterpriseIdentityLock,
    EnterpriseProfile,
    SourceDocument,
)

from .entity_resolution import (
    ResolutionResult,
    ResolutionStatus,
    normalize_company_name,
    normalize_credit_code,
    normalize_domain,
    normalize_field_value,
    resolve_enterprise,
)
from .field_fusion import (
    canonical_field_name,
    fuse_profile_fields,
    store_field_evidence,
    _confidence,
)


@dataclass(frozen=True)
class IngestionResult:
    document: SourceDocument
    profile: EnterpriseProfile | None
    resolution: ResolutionResult
    idempotent: bool


def _database_datetime(value: datetime) -> datetime:
    if settings.USE_TZ and timezone.is_naive(value):
        return timezone.make_aware(value, timezone.get_default_timezone())
    if not settings.USE_TZ and timezone.is_aware(value):
        return timezone.make_naive(value, timezone.get_default_timezone())
    return value


def _json_value(value: Any) -> Any:
    if isinstance(value, (Mapping, MappingProxyType)):
        return {str(key): _json_value(item) for key, item in value.items()}
    if isinstance(value, (tuple, list, set, frozenset)):
        return [_json_value(item) for item in value]
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise InvalidSourceData("JSON values must contain finite numbers")
        return str(value)
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    if isinstance(value, float):
        if not math.isfinite(value):
            raise InvalidSourceData("JSON values must contain finite numbers")
        return value
    if value is None or isinstance(value, (bool, int, str)):
        return value
    return str(value)


def _candidate_metadata(candidate: FieldCandidate) -> dict[str, Any]:
    return {
        "field_name": candidate.field_name,
        "value": _json_value(candidate.value),
        "source_url": candidate.source_url,
        "observed_at": candidate.observed_at.isoformat(),
        "snippet": candidate.evidence_snippet,
        "confidence": _json_value(candidate.confidence),
        "metadata": _json_value(candidate.metadata),
    }


def _content_hash(fetched_document: FetchedDocument) -> str:
    computed_hash = hashlib.sha256(fetched_document.content).hexdigest()
    provided_hash = fetched_document.content_hash
    if provided_hash is None:
        return computed_hash
    if not isinstance(provided_hash, str):
        raise InvalidSourceData("content_hash must be a SHA-256 hex digest")
    provided_hash = provided_hash.strip()
    if not provided_hash:
        return computed_hash
    if not re.fullmatch(r"[0-9a-fA-F]{64}", provided_hash):
        raise InvalidSourceData("content_hash must be a SHA-256 hex digest")
    if not hmac.compare_digest(provided_hash.casefold(), computed_hash):
        raise InvalidSourceData("content_hash does not match content")
    return computed_hash


def _validate_candidates(
    fetched_document: FetchedDocument,
    candidates: Iterable[FieldCandidate],
) -> None:
    document_url = SourceDocument._normalize_source_url(
        fetched_document.source_url,
    )
    document_observed_at = _database_datetime(fetched_document.observed_at)
    for candidate in candidates:
        if candidate.source_key != fetched_document.source_key:
            raise InvalidSourceData(
                "candidate source_key does not match document",
            )
        candidate_url = SourceDocument._normalize_source_url(
            candidate.source_url,
        )
        if candidate_url != document_url:
            raise InvalidSourceData(
                "candidate source_url does not match document",
            )
        if _database_datetime(candidate.observed_at) != document_observed_at:
            raise InvalidSourceData(
                "candidate observed_at does not match document",
            )
        _confidence(candidate.confidence)


def _identity(candidates: Iterable[FieldCandidate]) -> dict[str, Any]:
    values = {}
    ranks = {}
    for candidate in candidates:
        field_name = canonical_field_name(candidate.field_name)
        if field_name in {
            "name",
            "unified_credit_code",
            "registered_address",
            "legal_person",
            "filing_domain",
        }:
            normalized_value = normalize_field_value(
                field_name,
                candidate.value,
            )
            if normalized_value in (None, ""):
                continue
            rank = (_confidence(candidate.confidence), str(normalized_value))
            if field_name not in ranks or rank > ranks[field_name]:
                ranks[field_name] = rank
                values[field_name] = candidate.value
    return values


def _identity_lock_keys(
    candidates: Iterable[FieldCandidate],
) -> tuple[str, ...]:
    identity_keys = set()
    for candidate in candidates:
        field_name = canonical_field_name(candidate.field_name)
        if field_name == "unified_credit_code":
            normalized_value = normalize_credit_code(candidate.value)
            key_prefix = "credit_code"
        elif field_name == "filing_domain":
            normalized_value = normalize_domain(candidate.value)
            key_prefix = "domain"
        elif field_name == "name":
            normalized_value = normalize_company_name(candidate.value)
            key_prefix = "name"
        else:
            continue
        if normalized_value:
            identity_keys.add(f"{key_prefix}:{normalized_value}")
    return tuple(sorted(identity_keys))


def _lock_enterprise_identity(
    candidates: Iterable[FieldCandidate],
) -> None:
    for identity_key in _identity_lock_keys(candidates):
        encoded_key = identity_key.encode("utf-8")
        identity_hash = hashlib.sha256(encoded_key).hexdigest()
        identity_lock, _ = EnterpriseIdentityLock.objects.get_or_create(
            identity_hash=identity_hash,
            defaults={"identity_key": identity_key},
        )
        locked_rows = EnterpriseIdentityLock.objects.select_for_update()
        locked_rows.get(pk=identity_lock.pk)


def _source_record_key(
    fetched_document: FetchedDocument,
    explicit_key: Any,
) -> str:
    if not isinstance(explicit_key, str):
        raise InvalidSourceData("source_record_key must be a string")
    metadata_key = fetched_document.metadata.get("source_record_key", "")
    if not isinstance(metadata_key, str):
        raise InvalidSourceData(
            "metadata source_record_key must be a string",
        )
    return explicit_key.strip() or metadata_key.strip()


def _potential_profiles(
    identity: Mapping[str, Any],
    candidates: Iterable[FieldCandidate],
):
    query = models.Q()
    has_identity = False
    for candidate in candidates:
        field_name = canonical_field_name(candidate.field_name)
        if field_name == "unified_credit_code":
            credit_code = normalize_credit_code(candidate.value)
            if credit_code:
                query |= models.Q(unified_credit_code__iexact=credit_code)
                has_identity = True
        elif field_name == "name":
            name = str(candidate.value or "").strip()
            normalized_name = normalize_company_name(name)
            if normalized_name:
                query |= models.Q(normalized_name=normalized_name) | models.Q(
                    name__iexact=name,
                )
                has_identity = True
        elif field_name == "filing_domain":
            filing_domain = normalize_domain(candidate.value)
            if filing_domain:
                query |= models.Q(filing_domain__iexact=filing_domain)
                has_identity = True
    for field_name in ("registered_address", "legal_person"):
        value = str(identity.get(field_name) or "").strip()
        if value:
            query |= models.Q(**{f"{field_name}__iexact": value})
            has_identity = True
    if not has_identity:
        return EnterpriseProfile.objects.none()
    return EnterpriseProfile.objects.select_for_update().filter(query)


def _resolution_metadata(result: ResolutionResult) -> dict[str, Any]:
    return {
        "status": result.status.value,
        "reason": result.reason,
        "merge_reason": result.reason,
        "score": result.score,
        "hard_conflict": result.hard_conflict,
        "profile_id": result.profile.pk if result.profile else None,
    }


def _result_for_existing(document: SourceDocument) -> IngestionResult:
    metadata = document.metadata.get("resolution", {})
    profile_id = metadata.get("profile_id")
    profile = None
    if profile_id:
        profile = EnterpriseProfile.objects.filter(pk=profile_id).first()
    status_value = metadata.get("status", ResolutionStatus.REVIEW.value)
    try:
        status = ResolutionStatus(status_value)
    except ValueError:
        status = ResolutionStatus.REVIEW
    resolution = ResolutionResult(
        status=status,
        profile=profile,
        score=float(metadata.get("score", 0)),
        reason=metadata.get("reason", "document_already_ingested"),
        hard_conflict=bool(metadata.get("hard_conflict", False)),
    )
    return IngestionResult(
        document=document,
        profile=profile,
        resolution=resolution,
        idempotent=True,
    )


def _create_profile(identity: Mapping[str, Any]) -> EnterpriseProfile | None:
    name = str(identity.get("name") or "").strip()
    if not name:
        return None
    return EnterpriseProfile.objects.create(
        name=name,
        normalized_name=normalize_company_name(name),
        unified_credit_code=None,
    )


@transaction.atomic
def ingest_evidence(
    fetched_document: FetchedDocument,
    candidates: Iterable[FieldCandidate],
    *,
    source_record_key: str = "",
) -> IngestionResult:
    candidates = tuple(candidates)
    content_hash = _content_hash(fetched_document)
    _validate_candidates(fetched_document, candidates)
    source_record_key = _source_record_key(fetched_document, source_record_key)

    document_values = {
        "source_key": fetched_document.source_key,
        "source_url": fetched_document.source_url,
        "observed_at": _database_datetime(fetched_document.observed_at),
        "content_hash": content_hash,
        "source_record_key": source_record_key,
        "content_text": fetched_document.content.decode(
            "utf-8",
            errors="replace",
        )[:10000],
        "status": SourceDocument.Status.FETCHED,
        "metadata": {
            **_json_value(fetched_document.metadata),
            "content_type": fetched_document.content_type,
            "content_hash": content_hash,
            "source_record_key": source_record_key,
            "field_candidates": [
                _candidate_metadata(candidate) for candidate in candidates
            ],
        },
    }
    unsaved_document = SourceDocument(**document_values)
    identity_hash = unsaved_document.build_identity_hash()
    document, created = SourceDocument.objects.get_or_create(
        identity_hash=identity_hash,
        defaults=document_values,
    )
    if not created:
        document = SourceDocument.objects.select_for_update().get(
            pk=document.pk,
        )
        return _result_for_existing(document)

    identity = _identity(candidates)
    _lock_enterprise_identity(candidates)
    potential_profiles = _potential_profiles(identity, candidates)
    resolution = resolve_enterprise(
        identity,
        queryset=potential_profiles,
    )
    is_new_resolution = resolution.status == ResolutionStatus.NEW
    if is_new_resolution and potential_profiles.exists():
        resolution = ResolutionResult(
            status=ResolutionStatus.REVIEW,
            profile=None,
            score=0.0,
            reason="alternate_identity_match",
        )
    profile = resolution.profile
    if resolution.status == ResolutionStatus.NEW:
        profile = _create_profile(identity)
        if profile is None:
            resolution = ResolutionResult(
                status=ResolutionStatus.REVIEW,
                profile=None,
                score=0.0,
                reason="missing_enterprise_name",
            )
        else:
            resolution = ResolutionResult(
                status=ResolutionStatus.MATCHED,
                profile=profile,
                score=1.0,
                reason="new_profile_created",
            )

    conflicts: tuple[str, ...] = ()
    if profile is not None:
        stored_field_names = []
        for candidate in candidates:
            field_name = canonical_field_name(candidate.field_name)
            store_field_evidence(profile, document, candidate)
            stored_field_names.append(field_name)
        conflicts = fuse_profile_fields(profile, stored_field_names)
        document.status = SourceDocument.Status.EXTRACTED
    else:
        document.status = SourceDocument.Status.REJECTED

    document.metadata["resolution"] = _resolution_metadata(resolution)
    document.metadata["merge_reason"] = resolution.reason
    has_conflict = bool(conflicts or resolution.hard_conflict)
    document.metadata["conflict_status"] = has_conflict
    document.metadata["conflicting_fields"] = list(conflicts)
    document.save(update_fields={"status", "metadata", "updated_at"})

    return IngestionResult(
        document=document,
        profile=profile,
        resolution=resolution,
        idempotent=False,
    )
