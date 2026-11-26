from __future__ import annotations

from time import sleep

from django.db import OperationalError, connection, transaction
from django.db.models import Q

from apps.customer.models import Contact, Customer
from apps.spider.models import (
    EnterpriseContact,
    EnterpriseProfile,
)
from apps.spider.services.contact_validation import validate_cn_phone
from apps.spider.services.qualification import (
    evaluate_qualification,
    validated_contact_channels,
)


class ProfileNotQualified(ValueError):
    pass


class PublicPoolConflict(ValueError):
    pass


def _new_public_customer(profile: EnterpriseProfile) -> Customer:
    return Customer.objects.create(
        name=profile.name.strip(),
        address=(profile.operating_address or profile.registered_address).strip(),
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
            enterprise_profile__isnull=True,
        )
    matching = list(compatible[:2])
    created = len(matching) != 1
    customer = _new_public_customer(profile) if created else matching[0]
    claimed = EnterpriseProfile.objects.filter(
        pk=profile.pk,
        customer__isnull=True,
    ).update(customer=customer)
    if claimed:
        profile.customer_id = customer.pk
        return customer

    if created:
        customer.delete()
    winner_id = EnterpriseProfile.objects.values_list(
        "customer_id",
        flat=True,
    ).get(pk=profile.pk)
    if winner_id is None:
        raise PublicPoolConflict("企业档案认领发生冲突，请重试")
    profile.customer_id = winner_id
    return Customer.objects.select_for_update().get(pk=winner_id)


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
        if phone_result.status != "verified" or phone_result.normalized_value != phone:
            return None
    if contact.email and email and contact.email.casefold() != email.casefold():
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
        if existing.customer_id != customer.pk:
            raise PublicPoolConflict("来源联系人已关联其他客户")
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
    locked_profile = EnterpriseProfile.objects.select_for_update().get(pk=profile_id)
    decision = evaluate_qualification(locked_profile)
    if not decision.qualified:
        raise ProfileNotQualified(
            "enterprise profile does not meet public-pool admission requirements",
        )

    customer = _customer_for_profile(locked_profile)
    sources_by_id = (
        EnterpriseContact.objects.filter(
            profile=locked_profile,
            pk__in=decision.verified_marketable_contact_ids,
        )
        .select_related("source_document")
        .in_bulk()
    )
    for source_id in decision.verified_marketable_contact_ids:
        source = sources_by_id.get(source_id)
        if source is None:
            continue
        channels = validated_contact_channels(locked_profile, source)
        _import_contact(customer, source, channels)
    return customer


def import_qualified_profile(
    profile: EnterpriseProfile | int,
) -> Customer:
    profile_id = profile.pk if isinstance(profile, EnterpriseProfile) else profile
    for attempt in range(5):
        try:
            return _import_qualified_profile(profile_id)
        except OperationalError as exc:
            error_message = str(exc).casefold()
            is_sqlite_lock = connection.vendor == "sqlite" and "locked" in error_message
            if not is_sqlite_lock or attempt == 4:
                raise
            sleep(0.01 * (attempt + 1))
    raise AssertionError("unreachable")


__all__ = (
    "ProfileNotQualified",
    "PublicPoolConflict",
    "import_qualified_profile",
)
