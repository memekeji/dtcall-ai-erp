"""Commercial extensions: CPQ controls, quota, partner, portal and journeys."""
import hashlib
import secrets
from datetime import datetime, time, timedelta
from decimal import Decimal

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from apps.crm.models import (
    CPQApproval, CPQApprovalPolicy, CRMAuditLog, CRMEvent, CustomerPortalAccess,
    JourneyEnrollment, MarketingJourney, PartnerReferral, QuoteLine, SalesQuota, SalesTask,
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


def evaluate_cpq_approvals(*, quote, actor):
    lines = list(QuoteLine.active.filter(quote=quote))
    if not lines:
        return []
    max_discount = max(line.discount_rate for line in lines)
    margins = []
    for line in lines:
        net = line.subtotal - line.discount_amount
        margin = Decimal('100.00') if net <= 0 and line.cost_price <= 0 else (
            ((net - line.cost_price * line.quantity) / net * 100) if net > 0 else Decimal('-100.00')
        )
        margins.append(margin)
    min_margin = min(margins)
    matched = []
    with transaction.atomic():
        for policy in CPQApprovalPolicy.active.filter(is_active=True).order_by('id'):
            if max_discount < policy.min_discount_rate and min_margin >= policy.min_margin_rate:
                continue
            approval, _ = CPQApproval.objects.get_or_create(
                quote=quote, policy=policy,
                defaults={'reason': f'最大折扣 {max_discount:.2f}%，最低毛利 {min_margin:.2f}%'},
            )
            matched.append(approval)
        if matched:
            _audit(actor=actor, object_type='crm.quote', object_id=quote.id,
                   action='cpq_approval_requested', after_data={'approval_ids': [item.id for item in matched], 'max_discount_rate': str(max_discount), 'min_margin_rate': str(min_margin)})
            _event(event_type='cpq.approval_requested', aggregate_type='crm.quote', aggregate_id=quote.id,
                   key=f'cpq.approval_requested:{quote.id}:v:{quote.version_no}', payload={'quote_id': quote.id, 'approval_ids': [item.id for item in matched]})
    return matched


def decide_cpq_approval(*, approval, actor, decision, reason=''):
    if decision not in ('approved', 'rejected'):
        raise ValidationError('CPQ审批决定无效')
    with transaction.atomic():
        locked = CPQApproval.objects.select_for_update().select_related('policy').get(pk=approval.pk)
        if locked.status != 'pending':
            return locked
        if locked.policy.approver_id and locked.policy.approver_id != getattr(actor, 'id', None) and not getattr(actor, 'is_superuser', False):
            raise PermissionDenied('不是该CPQ策略审批人')
        locked.status = decision
        locked.decided_by = actor
        locked.decided_at = timezone.now()
        if reason:
            locked.reason = '\n'.join(filter(None, [locked.reason, str(reason).strip()]))
        locked.save(update_fields=['status', 'decided_by', 'decided_at', 'reason', 'updated_at'])
        _audit(actor=actor, object_type='crm.cpq_approval', object_id=locked.id,
               action=f'cpq_approval_{decision}', after_data={'quote_id': locked.quote_id, 'reason': reason})
        _event(event_type=f'cpq.approval_{decision}', aggregate_type='crm.cpq_approval', aggregate_id=locked.id,
               key=f'cpq.approval_{decision}:{locked.id}', payload={'quote_id': locked.quote_id, 'decision': decision})
    return locked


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


def advance_journey_enrollment(*, enrollment, actor=None, now=None):
    """Execute exactly one due journey step and schedule the next one."""
    now = now or timezone.now()
    with transaction.atomic():
        locked = JourneyEnrollment.objects.select_for_update().select_related('journey', 'customer', 'contact').get(pk=enrollment.pk)
        if locked.status != 'active' or (locked.next_action_at and locked.next_action_at > now):
            return locked
        step = locked.journey.steps.filter(deleted_at__isnull=True, step_no=locked.current_step).first()
        if step is None:
            locked.status = 'completed'
            locked.next_action_at = None
            locked.save(update_fields=['status', 'next_action_at', 'updated_at'])
            return locked
        if step.action_type == 'task':
            SalesTask.objects.create(
                title=str(step.config.get('title') or f'营销旅程：{locked.journey.name}'),
                description=str(step.config.get('description') or ''), owner=locked.journey.owner,
                customer=locked.customer, contact=locked.contact, created_by=actor,
            )
        elif step.action_type == 'campaign':
            _event(event_type='marketing_journey.campaign_requested', aggregate_type='crm.journey_enrollment', aggregate_id=locked.id,
                   key=f'marketing_journey.campaign_requested:{locked.id}:{step.step_no}', payload={'journey_id': locked.journey_id, 'enrollment_id': locked.id, 'campaign_id': step.config.get('campaign_id')})
        next_step = locked.journey.steps.filter(deleted_at__isnull=True, step_no__gt=step.step_no).order_by('step_no').first()
        if next_step is None:
            locked.status = 'completed'
            locked.next_action_at = None
        else:
            locked.current_step = next_step.step_no
            locked.next_action_at = now + timedelta(days=step.wait_days)
        locked.save(update_fields=['status', 'current_step', 'next_action_at', 'updated_at'])
        _audit(actor=actor, object_type='crm.journey_enrollment', object_id=locked.id,
               action='journey_step_advanced', after_data={'step_no': step.step_no, 'status': locked.status, 'next_step': locked.current_step if locked.status == 'active' else None})
        _event(event_type='marketing_journey.step_completed', aggregate_type='crm.journey_enrollment', aggregate_id=locked.id,
               key=f'marketing_journey.step_completed:{locked.id}:{step.step_no}', payload={'journey_id': locked.journey_id, 'step_no': step.step_no, 'status': locked.status})
    return locked
