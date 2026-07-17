from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from types import MappingProxyType
from typing import Any, Iterable, Mapping

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.spider.connectors.base import FetchedDocument, FieldCandidate
from apps.spider.models import EnterpriseProfile, SourceDocument

from .entity_resolution import (
    ResolutionResult,
    ResolutionStatus,
    normalize_company_name,
    resolve_enterprise,
)
from .field_fusion import (
    canonical_field_name,
    fuse_profile_fields,
    store_field_evidence,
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
        return str(value)
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    return str(value)


def _candidate_metadata(candidate: FieldCandidate) -> dict[str, Any]:
    return {
        "field_name": candidate.field_name,
        "value": _json_value(candidate.value),
        "source_url": candidate.source_url,
        "observed_at": candidate.observed_at.isoformat(),
        "snippet": candidate.evidence_snippet,
        "confidence": candidate.confidence,
        "metadata": _json_value(candidate.metadata),
    }


def _identity(candidates: Iterable[FieldCandidate]) -> dict[str, Any]:
    values = {}
    for candidate in candidates:
        field_name = canonical_field_name(candidate.field_name)
        if field_name in {
            "name",
            "unified_credit_code",
            "registered_address",
            "legal_person",
            "filing_domain",
        }:
            values.setdefault(field_name, candidate.value)
    return values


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
    profile = (
        EnterpriseProfile.objects.filter(pk=profile_id).first()
        if profile_id
        else None
    )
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
    content_hash = (fetched_document.content_hash or "").strip()
    if not content_hash:
        content_hash = hashlib.sha256(fetched_document.content).hexdigest()
    source_record_key = (
        source_record_key
        or fetched_document.metadata.get("source_record_key", "")
        or ""
    ).strip()

    unsaved_document = SourceDocument(
        source_key=fetched_document.source_key,
        source_url=fetched_document.source_url,
        observed_at=_database_datetime(fetched_document.observed_at),
        content_hash=content_hash,
        source_record_key=source_record_key,
    )
    identity_hash = unsaved_document.build_identity_hash()
    existing = (
        SourceDocument.objects.select_for_update()
        .filter(identity_hash=identity_hash)
        .first()
    )
    if existing is not None:
        return _result_for_existing(existing)

    document = SourceDocument.objects.create(
        source_key=fetched_document.source_key,
        source_url=fetched_document.source_url,
        observed_at=_database_datetime(fetched_document.observed_at),
        content_hash=content_hash,
        source_record_key=source_record_key,
        content_text=fetched_document.content.decode(
            "utf-8", errors="replace"
        )[:10000],
        status=SourceDocument.Status.FETCHED,
        metadata={
            **_json_value(fetched_document.metadata),
            "content_type": fetched_document.content_type,
            "content_hash": content_hash,
            "source_record_key": source_record_key,
            "field_candidates": [
                _candidate_metadata(candidate) for candidate in candidates
            ],
        },
    )

    identity = _identity(candidates)
    resolution = resolve_enterprise(
        identity,
        queryset=EnterpriseProfile.objects.select_for_update().all(),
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
        seen_fields = set()
        stored_field_names = []
        for candidate in candidates:
            field_name = canonical_field_name(candidate.field_name)
            if field_name in seen_fields:
                continue
            seen_fields.add(field_name)
            store_field_evidence(profile, document, candidate)
            stored_field_names.append(field_name)
        conflicts = fuse_profile_fields(profile, stored_field_names)
        document.status = SourceDocument.Status.EXTRACTED
    else:
        document.status = SourceDocument.Status.REJECTED

    document.metadata["resolution"] = _resolution_metadata(resolution)
    document.metadata["merge_reason"] = resolution.reason
    document.metadata["conflict_status"] = bool(
        conflicts or resolution.hard_conflict
    )
    document.metadata["conflicting_fields"] = list(conflicts)
    document.save(update_fields={"status", "metadata", "updated_at"})

    return IngestionResult(
        document=document,
        profile=profile,
        resolution=resolution,
        idempotent=False,
    )
