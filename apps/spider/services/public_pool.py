from __future__ import annotations

from threading import Lock, RLock

from django.db import transaction
from django.db.models import Q

from apps.customer.models import Contact, Customer
from apps.spider.models import (
    EnterpriseContact,
    EnterpriseProfile,
)
from apps.spider.services.contact_validation import validate_cn_phone
from apps.spider.services.qualification import (
    evaluate_qualification,
    marketable_contacts,
    validated_contact_channels,
)


class ProfileNotQualified(ValueError):
    pass


_PROFILE_LOCKS: dict[int, RLock] = {}
_PROFILE_LOCKS_GUARD = Lock()


def _profile_lock(profile_id: int) -> RLock:
    with _PROFILE_LOCKS_GUARD:
        return _PROFILE_LOCKS.setdefault(profile_id, RLock())


def _new_public_customer(profile: EnterpriseProfile) -> Customer:
    return Customer.objects.create(
        name=profile.name.strip(),
        address=(
            profile.operating_address or profile.registered_address
        ).strip(),
        tax_address=profile.registered_address.strip(),
        tax_num=(profile.unified_credit_code or "").strip(),
        market=profile.business_scope.strip(),
        content=(
            f"法定代表人：{profile.legal_person.strip()}\n"
            f"注册资本：{profile.registered_capital.strip()}"
        ),
        belong_uid=0,
        discard_time=0,
        delete_time=0,
    )


def _customer_for_profile(profile: EnterpriseProfile) -> Customer:
    if profile.customer_id:
        return Customer.objects.select_for_update().get(pk=profile.customer_id)

    credit_code = (profile.unified_credit_code or "").strip()
    compatible = Customer.objects.none()
    if credit_code:
        compatible = Customer.objects.select_for_update().filter(
            tax_num=credit_code,
            discard_time=0,
            delete_time=0,
        )
    matching = list(compatible[:2])
    customer = (
        matching[0] if len(matching) == 1 else _new_public_customer(profile)
    )
    profile.customer = customer
    profile.save(update_fields={"customer", "updated_at"})
    return customer


def _safe_manual_match(
    customer: Customer,
    source: EnterpriseContact,
    phone: str,
    email: str,
) -> Contact | None:
    identity_query = Q()
    if phone:
        identity_query |= Q(phone=phone)
    if source.phone and source.phone != phone:
        identity_query |= Q(phone=source.phone)
    if email:
        identity_query |= Q(email__iexact=email)
    matches = list(
        Contact.objects.select_for_update()
        .filter(customer=customer, source_enterprise_contact__isnull=True)
        .filter(identity_query)[:2]
    )
    if len(matches) != 1:
        return None
    contact = matches[0]
    if contact.phone and phone:
        phone_result = validate_cn_phone(contact.phone)
        if (
            phone_result.status != "verified"
            or phone_result.normalized_value != phone
        ):
            return None
    if (
        contact.email
        and email
        and contact.email.casefold() != email.casefold()
    ):
        return None
    return contact


def _source_snapshot(source: EnterpriseContact):
    return {
        "source_enterprise_contact": source,
        "source_verification_status": source.verification_status,
        "source_url": source.source_url,
        "public_purpose": source.public_purpose,
        "source_observed_at": source.observed_at,
    }


def _import_contact(
    customer: Customer,
    source: EnterpriseContact,
    channels: tuple[str, str],
) -> Contact:
    existing = (
        Contact.objects.select_for_update()
        .filter(
            source_enterprise_contact=source,
        )
        .first()
    )
    if existing is not None:
        return existing

    phone, email = channels
    contact = _safe_manual_match(customer, source, phone, email)
    snapshot = _source_snapshot(source)
    if contact is not None:
        update_fields = list(snapshot)
        for field_name, value in (
            ("contact_person", source.name),
            ("position", source.position),
            ("phone", phone),
            ("email", email),
        ):
            if not getattr(contact, field_name) and value:
                setattr(contact, field_name, value)
                update_fields.append(field_name)
        for field_name, value in snapshot.items():
            setattr(contact, field_name, value)
        contact.save(update_fields=update_fields)
        return contact

    return Contact.objects.create(
        customer=customer,
        contact_person=source.name,
        position=source.position or None,
        phone=phone,
        email=email or None,
        is_primary=not customer.contacts.filter(is_primary=True).exists(),
        **snapshot,
    )


@transaction.atomic
def _import_qualified_profile(profile_id: int) -> Customer:
    locked_profile = EnterpriseProfile.objects.select_for_update().get(
        pk=profile_id
    )
    decision = evaluate_qualification(locked_profile)
    if not decision.qualified:
        raise ProfileNotQualified(
            "enterprise profile does not meet public-pool admission requirements",
        )

    customer = _customer_for_profile(locked_profile)
    sources = marketable_contacts(locked_profile)
    for source in sources:
        channels = validated_contact_channels(locked_profile, source)
        _import_contact(customer, source, channels)
    return customer


def import_qualified_profile(
    profile: EnterpriseProfile | int,
) -> Customer:
    profile_id = (
        profile.pk if isinstance(profile, EnterpriseProfile) else profile
    )
    with _profile_lock(profile_id):
        return _import_qualified_profile(profile_id)


__all__ = ("ProfileNotQualified", "import_qualified_profile")
