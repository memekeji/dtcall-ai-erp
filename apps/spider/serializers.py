from decimal import Decimal
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from apps.spider.models import (
    EnterpriseCertificate,
    EnterpriseContact,
    EnterpriseDigitalProduct,
    EnterpriseFiling,
    EnterpriseFinancing,
    EnterpriseIPAsset,
    EnterpriseJobPosting,
    EnterpriseKeyPerson,
    EnterpriseNews,
    EnterpriseShareholder,
    EnterpriseTender,
)


IDENTITY_FIELDS = (
    "id",
    "customer_id",
    "name",
    "former_names",
    "unified_credit_code",
    "legal_person",
    "establishment_date",
    "registration_status",
    "enterprise_type",
    "registered_capital",
    "paid_in_capital",
    "registered_address",
    "operating_address",
    "industry_code",
    "industry_name",
    "company_size",
    "insured_employee_count",
    "taxpayer_qualification",
    "business_scope",
    "website",
    "filing_domain",
    "completeness",
    "confidence",
    "marketing_eligible",
    "last_refreshed_at",
)

SECTION_CONFIG = {
    "contacts": (
        EnterpriseContact,
        (
            "name",
            "position",
            "phone",
            "email",
            "type",
            "public_purpose",
            "verification_status",
            "confidence",
        ),
        ("-observed_at", "-pk"),
    ),
    "people": (
        EnterpriseKeyPerson,
        ("name", "position"),
        ("-observed_at", "-pk"),
    ),
    "shareholders": (
        EnterpriseShareholder,
        ("name", "ownership_ratio", "subscribed_capital"),
        ("-observed_at", "-pk"),
    ),
    "tenders": (
        EnterpriseTender,
        (
            "project_name",
            "tender_date",
            "purchaser",
            "winning_bidder",
            "amount",
            "contact_name",
            "contact_phone",
        ),
        ("-tender_date", "-pk"),
    ),
    "jobs": (
        EnterpriseJobPosting,
        ("title", "salary", "education", "experience", "location", "status"),
        ("-observed_at", "-pk"),
    ),
    "news": (
        EnterpriseNews,
        ("title", "published_at", "sentiment", "risk_tag"),
        ("-published_at", "-pk"),
    ),
    "ip_assets": (
        EnterpriseIPAsset,
        ("asset_type", "name", "registration_number", "status"),
        ("-observed_at", "-pk"),
    ),
    "filings": (
        EnterpriseFiling,
        ("website_name", "domain", "filing_number", "status"),
        ("-observed_at", "-pk"),
    ),
    "financing": (
        EnterpriseFinancing,
        ("round", "financing_date", "amount", "investor_name"),
        ("-financing_date", "-pk"),
    ),
    "certificates": (
        EnterpriseCertificate,
        ("name", "certificate_number", "valid_from", "valid_until", "status"),
        ("-valid_until", "-pk"),
    ),
    "digital_products": (
        EnterpriseDigitalProduct,
        ("product_type", "name", "public_url", "public_account", "status"),
        ("-observed_at", "-pk"),
    ),
}

SENSITIVE_QUERY_MARKERS = (
    "api_key",
    "apikey",
    "access_key",
    "auth",
    "credential",
    "password",
    "secret",
    "signature",
    "signed",
    "token",
)


def safe_public_url(value):
    rendered = str(value or "").strip()
    parsed = urlsplit(rendered)
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc:
        return ""
    hostname = parsed.hostname or ""
    if ":" in hostname and not hostname.startswith("["):
        hostname = f"[{hostname}]"
    netloc = hostname
    try:
        if parsed.port:
            netloc = f"{hostname}:{parsed.port}"
    except ValueError:
        return ""
    safe_query = urlencode([
        (key, query_value)
        for key, query_value in parse_qsl(parsed.query, keep_blank_values=True)
        if not any(
            marker in key.casefold()
            for marker in SENSITIVE_QUERY_MARKERS
        )
    ], doseq=True)
    return urlunsplit(
        (parsed.scheme.lower(), netloc, parsed.path, safe_query, "")
    )


def serialize_value(value, *, decimal_as_string=False):
    if value is None:
        return None
    if isinstance(value, Decimal):
        if decimal_as_string:
            return format(value, "f")
        return float(value)
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return value


def serialize_identity(profile):
    data = {
        field: serialize_value(getattr(profile, field))
        for field in IDENTITY_FIELDS
    }
    data["website"] = safe_public_url(profile.website)
    return data


def _record_provenance(record):
    document = record.source_document
    observed_at = record.observed_at
    if observed_at is None and document is not None:
        observed_at = document.observed_at
    return {
        "source_key": document.source_key if document else "",
        "source_record_key": record.source_record_key or "",
        "source_url": safe_public_url(
            record.source_url or (document.source_url if document else "")
        ),
        "observed_at": serialize_value(observed_at),
    }


def serialize_record(record, fields):
    data = {}
    for field in fields:
        value = getattr(record, field)
        data[field] = serialize_value(
            value,
            decimal_as_string=(
                isinstance(value, Decimal) and field != "confidence"
            ),
        )
    if "public_url" in data:
        data["public_url"] = safe_public_url(data["public_url"])
    data.update(_record_provenance(record))
    return data


def serialize_evidence(evidence):
    return {
        "field_name": evidence.field_name,
        "field_value": evidence.field_value,
        "evidence_snippet": evidence.evidence_snippet,
        "confidence": serialize_value(evidence.confidence),
        "observed_at": serialize_value(evidence.observed_at),
        "is_current": evidence.is_current,
        "is_conflicting": evidence.is_conflicting,
        "source_key": evidence.document.source_key,
        "source_record_key": evidence.document.source_record_key or "",
        "source_url": safe_public_url(evidence.document.source_url),
    }


def _page(queryset, *, page, limit, serializer):
    count = queryset.count()
    start = (page - 1) * limit
    items = [serializer(item) for item in queryset[start:start + limit]]
    return {
        "items": items,
        "page": page,
        "limit": limit,
        "count": count,
        "has_next": start + limit < count,
    }


def serialize_section(profile, section, *, page=1, limit=20):
    if section == "evidence":
        queryset = profile.field_evidence.select_related("document").order_by(
            "-observed_at", "-pk"
        )
        return _page(
            queryset,
            page=page,
            limit=limit,
            serializer=serialize_evidence,
        )

    model, fields, ordering = SECTION_CONFIG[section]
    queryset = model.objects.filter(profile=profile).select_related(
        "source_document"
    ).order_by(*ordering)
    return _page(
        queryset,
        page=page,
        limit=limit,
        serializer=lambda record: serialize_record(record, fields),
    )


def serialize_dossier(profile, *, selected_section=None, page=1, limit=20):
    data = {"identity": serialize_identity(profile)}
    sections = (
        (selected_section,)
        if selected_section
        else (*SECTION_CONFIG, "evidence")
    )
    for section in sections:
        section_page = page if section == selected_section else 1
        section_limit = limit if section == selected_section else 20
        data[section] = serialize_section(
            profile,
            section,
            page=section_page,
            limit=section_limit,
        )
    return data
