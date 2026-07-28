"""Commercial extensions: CPQ controls, quota, partner, portal and journeys."""
import hashlib
import secrets
from datetime import datetime, time
from decimal import Decimal

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from apps.crm.models import (
    CRMAuditLog, CRMEvent, CustomerPortalAccess, JourneyEnrollment,
    MarketingJourney, PartnerReferral, SalesQuota,
)


def _day_end(value):
    moment = datetime.combine(value, time.max)
    return timezone.make_aware(moment, timezone.get_current_timezone()) if timezone.is_aware(timezone.now()) else moment


def _audit(*, actor, object_type, object_id, action, after_data):
    CRMAuditLog.objects.create(
        actor=actor, object_type=object_type, object_id=str(object_id), action=action,
        after_data=after_data, source='crm.commercial',
    )


def _event(*, event_type, aggregate_type, aggregate_id, payload, key):
    return CRMEvent.objects.create(
        event_type=event_type, aggregate_type=aggregate_type, aggregate_id=str(aggregate_id),
        payload=payload, idempotency_key=key,
    )


def issue_portal_access(*, contact, actor, scopes, expires_at):
    if not getattr(actor, 'pk', None) or not getattr(contact, 'pk', None):
        raise ValidationError('联系人和签发人必须已保存')
    if not isinstance(scopes, list) or not scopes or not all(isinstance(scope, str) and scope for scope in scopes):
        raise ValidationError('门户授权范围不能为空')
    if hasattr(expires_at, 'year') and not isinstance(expires_at, datetime):
        expires_at = _day_end(expires_at)
    if not expires_at or expires_at <= timezone.now():
        raise ValidationError('门户访问到期时间必须在未来')
    token = secrets.token_urlsafe(32)
    digest = hashlib.sha256(token.encode('utf-8')).hexdigest()
    with transaction.atomic():
        access = CustomerPortalAccess.objects.create(
            contact=contact, token_digest=digest, scopes=sorted(set(scopes)),
            expires_at=expires_at, issued_by=actor,
        )
        _audit(actor=actor, object_type='crm.customer_portal_access', object_id=access.id,
               action='portal_access_issued', after_data={'contact_id': contact.id, 'scopes': access.scopes})
        _event(event_type='portal_access.issued', aggregate_type='crm.customer_portal_access',
               aggregate_id=access.id, key=f'portal_access.issued:{access.id}', payload={'contact_id': contact.id, 'scopes': access.scopes})
    return access, token


def verify_portal_access(*, token, required_scope=None):
    digest = hashlib.sha256(str(token or '').encode('utf-8')).hexdigest()
    access = CustomerPortalAccess.objects.select_related('contact', 'contact__customer').filter(token_digest=digest).first()
    if access is None or access.status != 'active' or access.expires_at <= timezone.now():
        raise PermissionDenied('门户访问无效或已过期')
    if required_scope and required_scope not in access.scopes:
        raise PermissionDenied('门户访问范围不足')
    return access


def record_quota_attainment(*, quota, amount, actor):
    amount = Decimal(str(amount))
    if amount < 0:
        raise ValidationError('配额达成金额不能为负数')
    with transaction.atomic():
        locked = SalesQuota.objects.select_for_update().get(pk=quota.pk)
        locked.attained_amount += amount
        locked.save(update_fields=['attained_amount', 'updated_at'])
        _audit(actor=actor, object_type='crm.sales_quota', object_id=locked.id,
               action='quota_attainment_recorded', after_data={'amount': str(amount), 'attained_amount': str(locked.attained_amount)})
        _event(event_type='sales_quota.attainment_recorded', aggregate_type='crm.sales_quota', aggregate_id=locked.id,
               key=f'sales_quota.attainment_recorded:{locked.id}:{locked.updated_at.isoformat()}', payload={'amount': str(amount), 'attained_amount': str(locked.attained_amount)})
    return locked


def register_partner_referral(*, partner, customer, actor, opportunity=None, referral_fee_rate=Decimal('0.00')):
    if not partner.is_active:
        raise ValidationError('合作伙伴未启用')
    referral_fee_rate = Decimal(str(referral_fee_rate))
    if not 0 <= referral_fee_rate <= 100:
        raise ValidationError('分佣比例必须在 0 到 100 之间')
    with transaction.atomic():
        referral = PartnerReferral.objects.create(
            partner=partner, customer=customer, opportunity=opportunity,
            referral_fee_rate=referral_fee_rate, registered_by=actor,
        )
        _audit(actor=actor, object_type='crm.partner_referral', object_id=referral.id,
               action='partner_referral_registered', after_data={'partner_id': partner.id, 'customer_id': customer.id, 'opportunity_id': opportunity.id if opportunity else None})
        _event(event_type='partner_referral.registered', aggregate_type='crm.partner_referral', aggregate_id=referral.id,
               key=f'partner_referral.registered:{referral.id}', payload={'partner_id': partner.id, 'customer_id': customer.id})
    return referral


def enroll_customer_in_journey(*, journey, customer, actor, contact=None):
    if journey.status != 'active':
        raise ValidationError('只有启用的营销旅程允许入组')
    first_step = journey.steps.filter(deleted_at__isnull=True).order_by('step_no').first()
    if first_step is None:
        raise ValidationError('营销旅程至少需要一个步骤')
    with transaction.atomic():
        enrollment, created = JourneyEnrollment.objects.get_or_create(
            journey=journey, customer=customer,
            defaults={'contact': contact, 'current_step': first_step.step_no, 'next_action_at': timezone.now()},
        )
        if created:
            _audit(actor=actor, object_type='crm.journey_enrollment', object_id=enrollment.id,
                   action='journey_enrolled', after_data={'journey_id': journey.id, 'customer_id': customer.id, 'step_no': first_step.step_no})
            _event(event_type='marketing_journey.enrolled', aggregate_type='crm.journey_enrollment', aggregate_id=enrollment.id,
                   key=f'marketing_journey.enrolled:{enrollment.id}', payload={'journey_id': journey.id, 'customer_id': customer.id})
    return enrollment
