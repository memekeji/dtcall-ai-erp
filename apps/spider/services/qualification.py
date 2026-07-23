from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from urllib.parse import urlsplit

from django.db.models import QuerySet

from apps.spider.models import (
    EnterpriseContact,
    EnterpriseProfile,
    SourceDocument,
)
from apps.spider.services.contact_validation import (
    validate_cn_phone,
    validate_email,
)


CORE_FIELDS = (
    "name",
    "unified_credit_code",
    "legal_person",
    "establishment_date",
    "registered_capital",
    "registered_address",
    "business_scope",
)
CORE_GROUPS = (
    ("identity", ("name", "unified_credit_code")),
    (
        "registration",
        ("legal_person", "establishment_date", "registered_capital"),
    ),
    ("location", ("registered_address",)),
    ("business_scope", ("business_scope",)),
)
MARKETABLE_CONTACT_TYPES = frozenset(
    {
        EnterpriseContact.Type.BUSINESS,
        EnterpriseContact.Type.SALES,
        EnterpriseContact.Type.PROCUREMENT,
        EnterpriseContact.Type.MANAGEMENT,
    }
)
ADMISSIBLE_CONTACT_TYPES = MARKETABLE_CONTACT_TYPES | {
    EnterpriseContact.Type.RECRUITMENT,
}
INELIGIBLE_PURPOSE_MARKERS = (
    "私人",
    "个人",
    "私用",
    "非公开",
    "未知",
    "不明",
    "未说明",
)


@dataclass(frozen=True)
class QualificationDecision:
    qualified: bool
    core_completeness: float
    independent_source_count: int
    verified_contact_count: int
    missing_groups: tuple[str, ...]
    next_connectors: tuple[str, ...]
    reason_codes: tuple[str, ...]
    named_contact_count: int
    named_contact_coverage: float


def _has_value(value) -> bool:
    if isinstance(value, str):
        return bool(value.strip())
    return value is not None


def _document_candidates(document: SourceDocument):
    metadata = document.metadata
    if not isinstance(metadata, Mapping):
        return ()
    candidates = metadata.get("field_candidates", ())
    if not isinstance(candidates, list):
        return ()
    return tuple(item for item in candidates if isinstance(item, Mapping))


def _website_domain(profile: EnterpriseProfile, source_url: str) -> str:
    if profile.filing_domain:
        return profile.filing_domain
    for value in (profile.website, source_url):
        hostname = urlsplit(value or "").hostname
        if hostname:
            return hostname
    return ""


def _validated_channels(
    profile: EnterpriseProfile,
    document: SourceDocument,
    value: Mapping,
):
    phone = str(value.get("phone") or "").strip()
    email = str(value.get("email") or "").strip()
    if not phone and not email:
        return None

    phone_result = validate_cn_phone(phone) if phone else None
    email_result = (
        validate_email(
            email,
            (
                _website_domain(profile, document.source_url)
                if document.source_key == "website"
                else None
            ),
        )
        if email
        else None
    )
    if email_result and email_result.status == "invalid":
        return None

    normalized_phone = (
        phone_result.normalized_value
        if phone_result and phone_result.status == "verified"
        else ""
    )
    normalized_email = email_result.normalized_value if email_result else ""
    if not normalized_phone and not normalized_email:
        return None
    defensively_verified = bool(
        (phone_result and phone_result.status == "verified")
        or (email_result and email_result.status == "verified")
    )
    return normalized_phone, normalized_email, defensively_verified


def _admitted_values(
    profile: EnterpriseProfile,
    document: SourceDocument,
    candidate: Mapping,
):
    field_name = candidate.get("field_name")
    expected_field = {
        "website": "contact",
        "tender-public": "public_contact",
        "recruitment-public": "public_contact",
    }.get(document.source_key)
    if field_name != expected_field:
        return None

    value = candidate.get("value")
    if not isinstance(value, Mapping):
        return None
    source_url = candidate.get("source_url")
    if not isinstance(source_url, str) or not source_url.strip():
        return None
    if SourceDocument._normalize_source_url(
        source_url,
    ) != SourceDocument._normalize_source_url(document.source_url):
        return None

    if document.source_key == "website":
        contact_type = str(value.get("type") or "").strip()
        public_purpose = str(value.get("public_purpose") or "").strip()
        source_status = str(value.get("verification_status") or "").strip()
    elif document.source_key == "tender-public":
        contact_type = EnterpriseContact.Type.PROCUREMENT
        public_purpose = "公开招标采购联系"
        source_status = EnterpriseContact.VerificationStatus.VERIFIED
    else:
        contact_type = EnterpriseContact.Type.RECRUITMENT
        public_purpose = "公开招聘联系"
        source_status = EnterpriseContact.VerificationStatus.VERIFIED

    if (
        contact_type not in ADMISSIBLE_CONTACT_TYPES
        or not public_purpose
        or any(marker in public_purpose for marker in INELIGIBLE_PURPOSE_MARKERS)
        or source_status
        in {
            EnterpriseContact.VerificationStatus.INVALID,
            EnterpriseContact.VerificationStatus.CONFLICTING,
        }
    ):
        return None

    channels = _validated_channels(profile, document, value)
    if channels is None:
        return None
    phone, email, defensively_verified = channels
    if document.source_key == "website":
        verification_status = (
            EnterpriseContact.VerificationStatus.VERIFIED
            if source_status == EnterpriseContact.VerificationStatus.VERIFIED
            and defensively_verified
            else EnterpriseContact.VerificationStatus.UNVERIFIED
        )
    else:
        verification_status = EnterpriseContact.VerificationStatus.VERIFIED

    return {
        "name": str(value.get("name") or "").strip(),
        "position": str(value.get("position") or "").strip(),
        "phone": phone,
        "email": email,
        "type": contact_type,
        "public_purpose": public_purpose,
        "verification_status": verification_status,
        "source_url": source_url.strip(),
        "observed_at": document.observed_at,
    }


def _source_record_key(document: SourceDocument, values: Mapping) -> str:
    identity = {
        "source_key": document.source_key,
        "name": values["name"].casefold(),
        "position": values["position"].casefold(),
        "phone": values["phone"],
        "email": values["email"].casefold(),
        "type": values["type"],
        "public_purpose": values["public_purpose"],
        "source_url": values["source_url"],
    }
    rendered = json.dumps(identity, ensure_ascii=True, sort_keys=True)
    return hashlib.sha256(rendered.encode("utf-8")).hexdigest()


def _profile_documents(profile: EnterpriseProfile) -> QuerySet:
    return (
        SourceDocument.objects.filter(
            field_evidence__profile=profile,
            status=SourceDocument.Status.EXTRACTED,
        )
        .distinct()
        .order_by("pk")
    )


def materialize_public_contacts(
    profile: EnterpriseProfile,
) -> tuple[EnterpriseContact, ...]:
    admitted = []
    for document in _profile_documents(profile):
        if document.source_key not in {
            "website",
            "tender-public",
            "recruitment-public",
        }:
            continue
        for candidate in _document_candidates(document):
            values = _admitted_values(profile, document, candidate)
            if values is None:
                continue
            source_record_key = _source_record_key(document, values)
            contact, _ = EnterpriseContact.objects.update_or_create(
                profile=profile,
                source_document=document,
                source_record_key=source_record_key,
                defaults=values,
            )
            admitted.append(contact)
    return tuple(admitted)


def _source_keys(profile: EnterpriseProfile) -> tuple[str, ...]:
    evidence_keys = profile.field_evidence.filter(
        document__status=SourceDocument.Status.EXTRACTED,
    ).values_list("document__source_key", flat=True)
    contact_keys = profile.enterprisecontacts.filter(
        source_document__status=SourceDocument.Status.EXTRACTED,
    ).values_list("source_document__source_key", flat=True)
    return tuple(dict.fromkeys((*evidence_keys, *contact_keys)))


def marketable_contacts(profile: EnterpriseProfile) -> QuerySet:
    contacts = (
        profile.enterprisecontacts.filter(
            source_document__status=SourceDocument.Status.EXTRACTED,
            verification_status=EnterpriseContact.VerificationStatus.VERIFIED,
            type__in=MARKETABLE_CONTACT_TYPES,
        )
        .exclude(phone="", email="")
        .exclude(
            source_url="",
        )
        .exclude(public_purpose="")
    )
    for marker in INELIGIBLE_PURPOSE_MARKERS:
        contacts = contacts.exclude(public_purpose__icontains=marker)
    return contacts


def _validated_enterprise_contact_channels(
    profile: EnterpriseProfile,
    contact: EnterpriseContact,
) -> tuple[str, str] | None:
    phone_result = validate_cn_phone(contact.phone) if contact.phone else None
    document = contact.source_document
    email_domain = (
        _website_domain(profile, contact.source_url)
        if document and document.source_key == "website"
        else None
    )
    email_result = validate_email(contact.email, email_domain) if contact.email else None

    normalized_phone = (
        phone_result.normalized_value
        if phone_result and phone_result.status == "verified"
        else ""
    )
    normalized_email = (
        email_result.normalized_value
        if email_result and email_result.status != "invalid"
        else ""
    )
    has_verified_channel = bool(
        normalized_phone or (email_result and email_result.status == "verified")
    )
    if not has_verified_channel:
        return None
    return normalized_phone, normalized_email


def valid_marketable_contacts(
    profile: EnterpriseProfile,
) -> tuple[EnterpriseContact, ...]:
    contacts = []
    for contact in marketable_contacts(profile).order_by("pk"):
        channels = _validated_enterprise_contact_channels(profile, contact)
        if channels is None:
            continue
        phone, email = channels
        update_fields = []
        if contact.phone != phone:
            contact.phone = phone
            update_fields.append("phone")
        if contact.email != email:
            contact.email = email
            update_fields.append("email")
        if update_fields:
            contact.save(update_fields=update_fields + ["updated_at"])
        contacts.append(contact)
    return tuple(contacts)


def _ordered_connectors(
    missing_groups: tuple[str, ...],
    existing_sources: tuple[str, ...],
) -> tuple[str, ...]:
    result = []

    def add(connector):
        if connector not in result:
            result.append(connector)

    if any(
        group in missing_groups
        for group in ("identity", "registration", "location", "business_scope")
    ):
        add("registry-public")
    if "public_business_contact" in missing_groups:
        add("website")
        add("tender-public")
    if "independent_source" in missing_groups:
        for connector in (
            "icp-public",
            "website",
            "tender-public",
            "recruitment-public",
        ):
            if connector not in existing_sources:
                add(connector)
    return tuple(result)


def evaluate_qualification(
    profile: EnterpriseProfile,
) -> QualificationDecision:
    materialize_public_contacts(profile)
    present_fields = {
        field_name: _has_value(getattr(profile, field_name))
        for field_name in CORE_FIELDS
    }
    core_completeness = sum(present_fields.values()) / len(CORE_FIELDS)
    source_keys = _source_keys(profile)
    admitted_contacts = list(valid_marketable_contacts(profile))
    verified_contact_count = len(admitted_contacts)

    missing_groups = [
        group
        for group, fields in CORE_GROUPS
        if any(not present_fields[field] for field in fields)
    ]
    if verified_contact_count == 0:
        missing_groups.append("public_business_contact")
    if len(source_keys) < 2:
        missing_groups.append("independent_source")
    missing_groups_tuple = tuple(dict.fromkeys(missing_groups))

    qualified = (
        core_completeness >= 0.90
        and len(source_keys) >= 2
        and verified_contact_count >= 1
    )
    reason_codes = []
    if core_completeness < 0.90:
        reason_codes.append("core_incomplete")
    if len(source_keys) < 2:
        reason_codes.append("insufficient_independent_sources")
    if verified_contact_count < 1:
        reason_codes.append("missing_verified_public_business_contact")
    if qualified:
        reason_codes.append("qualified")

    named_contact_count = sum(
        bool(contact.name.strip() and contact.position.strip())
        for contact in admitted_contacts
    )
    named_contact_coverage = (
        named_contact_count / verified_contact_count if verified_contact_count else 0.0
    )
    profile.completeness = Decimal(str(core_completeness)).quantize(Decimal("0.01"))
    profile.marketing_eligible = qualified
    profile.save(
        update_fields={"completeness", "marketing_eligible", "updated_at"},
    )
    return QualificationDecision(
        qualified=qualified,
        core_completeness=core_completeness,
        independent_source_count=len(source_keys),
        verified_contact_count=verified_contact_count,
        missing_groups=missing_groups_tuple,
        next_connectors=_ordered_connectors(missing_groups_tuple, source_keys),
        reason_codes=tuple(reason_codes),
        named_contact_count=named_contact_count,
        named_contact_coverage=named_contact_coverage,
    )


__all__ = (
    "MARKETABLE_CONTACT_TYPES",
    "QualificationDecision",
    "evaluate_qualification",
    "marketable_contacts",
    "materialize_public_contacts",
    "valid_marketable_contacts",
)
