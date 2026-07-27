"""Transactional lifecycle operations for B2B sales leads."""
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
import hashlib
import re
from typing import Optional

from django.db import connection, transaction
from django.db.transaction import TransactionManagementError
from django.utils import timezone

from apps.crm.models import CRMAuditLog, Lead, Opportunity, OpportunityStage, SalesPipeline
from apps.customer.models import Contact, Customer
from apps.department.models import Department

from .selectors import (
    active_customer_queryset,
    active_lead_queryset,
    customer_contact_queryset,
    lead_conversion_opportunity,
)


class LeadLifecycleError(Exception):
    """Base exception for lead lifecycle business-rule violations."""


class LeadStateTransitionError(LeadLifecycleError):
    """Raised when a requested lead status transition is not allowed."""


class LeadConversionError(LeadLifecycleError):
    """Raised when a lead cannot be converted into B2B customer data."""


@dataclass(frozen=True)
class LeadIdentity:
    """Normalized matching values; the source Lead is deliberately untouched."""

    phone: str
    email: str
    company_name: str
    contact_name: str


@dataclass(frozen=True)
class InitialOpportunity:
    """Typed optional sales-opportunity request used during lead conversion."""

    name: str
    pipeline: SalesPipeline
    stage: OpportunityStage
    amount: Decimal = Decimal('0.00')
    expected_close_date: Optional[date] = None
    description: str = ''


@dataclass(frozen=True)
class LeadConversionResult:
    lead: Lead
    customer: Customer
    contact: Contact
    opportunity: Optional[Opportunity] = None

    @property
    def customer_id(self):
        return self.customer.id

    @property
    def contact_id(self):
        return self.contact.id


_SPACE_RE = re.compile(r'\s+')
_DIGITS_RE = re.compile(r'\D+')


def _normalize_text(value):
    return _SPACE_RE.sub('', (value or '').strip()).casefold()


def _display_text(value):
    return (value or '').strip()


def _normalize_phone(value):
    number = _DIGITS_RE.sub('', value or '')
    if len(number) == 13 and number.startswith('86'):
        return number[2:]
    return number


def normalize_lead(lead):
    """Return canonical matching values without mutating persistent lead data."""
    if not isinstance(lead, Lead):
        raise TypeError('lead 必须是 Lead 模型实例')
    return LeadIdentity(
        phone=_normalize_phone(lead.phone),
        email=_normalize_text(lead.email),
        company_name=_normalize_text(lead.company_name),
        contact_name=_normalize_text(lead.contact_name),
    )


def find_lead_duplicates(lead):
    """Find active, distinct leads sharing phone, email, or company/contact."""
    identity = normalize_lead(lead)
    duplicate_ids = []
    for candidate in active_lead_queryset().exclude(pk=lead.pk).only(
        'id', 'phone', 'email', 'company_name', 'contact_name'
    ):
        candidate_identity = normalize_lead(candidate)
        same_phone = bool(identity.phone and identity.phone == candidate_identity.phone)
        same_email = bool(identity.email and identity.email == candidate_identity.email)
        same_company_contact = bool(
            identity.company_name and identity.contact_name
            and identity.company_name == candidate_identity.company_name
            and identity.contact_name == candidate_identity.contact_name
        )
        if same_phone or same_email or same_company_contact:
            duplicate_ids.append(candidate.id)
    return active_lead_queryset().filter(pk__in=duplicate_ids)


_STATUS_TRANSITIONS = {
    Lead.Status.NEW: frozenset({
        Lead.Status.ASSIGNED, Lead.Status.CONTACTED, Lead.Status.NURTURING,
        Lead.Status.QUALIFIED, Lead.Status.INVALID,
    }),
    Lead.Status.ASSIGNED: frozenset({
        Lead.Status.CONTACTED, Lead.Status.NURTURING,
        Lead.Status.QUALIFIED, Lead.Status.INVALID,
    }),
    Lead.Status.CONTACTED: frozenset({
        Lead.Status.NURTURING, Lead.Status.QUALIFIED, Lead.Status.INVALID,
    }),
    Lead.Status.NURTURING: frozenset({
        Lead.Status.CONTACTED, Lead.Status.QUALIFIED, Lead.Status.INVALID,
    }),
    Lead.Status.QUALIFIED: frozenset({Lead.Status.INVALID}),
    Lead.Status.INVALID: frozenset(),
    Lead.Status.CONVERTED: frozenset(),
}


def _locked_active_lead(lead_id):
    try:
        return active_lead_queryset().select_for_update().get(pk=lead_id)
    except Lead.DoesNotExist as exc:
        raise LeadLifecycleError('线索不存在或已删除') from exc


def _acquire_company_identity_lock(normalized_company_name):
    """Serialize customer resolution for one stable normalized company identity."""
    if not connection.in_atomic_block:
        raise TransactionManagementError('企业主数据锁必须在 transaction.atomic 内获取')
    if connection.vendor != 'postgresql':
        return
    digest = hashlib.sha256(normalized_company_name.encode('utf-8')).digest()
    lock_key = int.from_bytes(digest[:8], byteorder='big', signed=True)
    with connection.cursor() as cursor:
        cursor.execute('SELECT pg_advisory_xact_lock(%s)', [lock_key])


def assign_lead(lead_id, *, owner, department, now=None):
    """Assign a lead and record assignment activity without faking a response."""
    if not getattr(owner, 'pk', None):
        raise LeadLifecycleError('线索负责人必须是已保存的用户')
    if not isinstance(department, Department) or not department.pk:
        raise LeadLifecycleError('线索部门必须是已保存的部门')
    now = now or timezone.now()
    with transaction.atomic():
        lead = _locked_active_lead(lead_id)
        if lead.status in (Lead.Status.INVALID, Lead.Status.CONVERTED):
            raise LeadStateTransitionError('终态线索不能重新分配')
        lead.owner = owner
        lead.department = department
        if lead.status == Lead.Status.NEW:
            lead.status = Lead.Status.ASSIGNED
        lead.last_activity_at = now
        lead.save()
        return lead


def change_lead_status(lead_id, target_status, *, invalid_reason='', now=None):
    """Advance an active lead through the defined lifecycle state machine."""
    valid_statuses = {choice for choice, _ in Lead.Status.choices}
    if target_status not in valid_statuses:
        raise LeadStateTransitionError('未知线索状态')
    reason = _display_text(invalid_reason)
    if target_status == Lead.Status.INVALID and not reason:
        raise LeadStateTransitionError('无效线索必须填写无效原因')

    now = now or timezone.now()
    with transaction.atomic():
        lead = _locked_active_lead(lead_id)
        if target_status == Lead.Status.CONVERTED:
            raise LeadStateTransitionError('线索必须通过 convert_lead 转化')
        if target_status != lead.status and target_status not in _STATUS_TRANSITIONS[lead.status]:
            raise LeadStateTransitionError(
                f'不允许从 {lead.status} 迁移到 {target_status}'
            )
        if target_status == Lead.Status.INVALID:
            lead.invalid_reason = reason
        elif target_status != Lead.Status.INVALID:
            lead.invalid_reason = ''
        if target_status == Lead.Status.CONTACTED and lead.first_response_at is None:
            lead.first_response_at = now
        lead.status = target_status
        lead.last_activity_at = now
        lead.save()
        return lead


def _matching_customers(identity):
    matching_ids = []
    for customer in active_customer_queryset().only('id', 'name'):
        if _normalize_text(customer.name) == identity.company_name:
            matching_ids.append(customer.id)
    if not matching_ids:
        return []
    return list(active_customer_queryset().select_for_update().filter(
        pk__in=matching_ids
    ).order_by('id'))


def _matching_contacts(customers, identity):
    matches = []
    for customer in customers:
        contacts = customer_contact_queryset(customer).select_for_update().only(
            'id', 'customer_id', 'contact_person', 'phone', 'email'
        )
        for contact in contacts:
            phone_matches = bool(
                identity.phone and _normalize_phone(contact.phone) == identity.phone
            )
            email_matches = bool(
                identity.email and _normalize_text(contact.email) == identity.email
            )
            if phone_matches or email_matches:
                matches.append(contact)
    return matches


def _resolve_customer_and_contact(identity):
    customers = _matching_customers(identity)
    if not customers:
        return None, None

    contacts = _matching_contacts(customers, identity)
    if len(contacts) == 1:
        contact = contacts[0]
        customer = next(item for item in customers if item.id == contact.customer_id)
        return customer, contact
    if len(contacts) > 1:
        raise LeadConversionError('多个同名客户存在重复联系方式，请显式选择客户和联系人')
    if len(customers) > 1:
        raise LeadConversionError('存在多个同名客户且无法唯一匹配联系人，请显式选择客户')
    return customers[0], None


def _validate_initial_opportunity(request):
    if request is None:
        return
    if not isinstance(request, InitialOpportunity):
        raise LeadConversionError('initial_opportunity 必须是 InitialOpportunity')
    if not _display_text(request.name):
        raise LeadConversionError('初始商机名称不能为空')
    if not isinstance(request.pipeline, SalesPipeline) or not request.pipeline.pk:
        raise LeadConversionError('初始商机必须提供已保存的销售流程对象')
    if not isinstance(request.stage, OpportunityStage) or not request.stage.pk:
        raise LeadConversionError('初始商机必须提供已保存的销售阶段对象')
    if request.pipeline.deleted_at or request.stage.deleted_at:
        raise LeadConversionError('初始商机不能使用已删除的流程或阶段')
    if request.stage.pipeline_id != request.pipeline.id:
        raise LeadConversionError('初始商机阶段必须属于所选销售流程')


def _converted_result(lead):
    if not lead.converted_customer_id or not lead.converted_contact_id:
        raise LeadConversionError('已转化线索缺少客户或联系人引用')
    customer = lead.converted_customer
    contact = lead.converted_contact
    if contact.customer_id != customer.id:
        raise LeadConversionError('已转化线索的客户与联系人不一致')
    return LeadConversionResult(
        lead=lead,
        customer=customer,
        contact=contact,
        opportunity=lead_conversion_opportunity(lead),
    )


def convert_lead(lead_id, *, actor=None, initial_opportunity=None):
    """Atomically convert a qualified B2B lead and return an idempotent result."""
    _validate_initial_opportunity(initial_opportunity)
    with transaction.atomic():
        lead = _locked_active_lead(lead_id)
        if lead.status == Lead.Status.CONVERTED:
            return _converted_result(lead)
        if lead.status == Lead.Status.INVALID:
            raise LeadConversionError('无效线索不能转化')
        if lead.status != Lead.Status.QUALIFIED:
            raise LeadConversionError('只有已确认线索可以转化')
        previous_status = lead.status

        identity = normalize_lead(lead)
        if not identity.company_name:
            raise LeadConversionError('B2B 线索转化必须提供企业名称')
        if not identity.phone and not identity.email:
            raise LeadConversionError('线索转化必须提供手机号或邮箱')

        _acquire_company_identity_lock(identity.company_name)
        customer, contact = _resolve_customer_and_contact(identity)
        if customer is None:
            customer = Customer.objects.create(
                name=_display_text(lead.company_name),
                admin_id=getattr(actor, 'id', 0) or 0,
                belong_uid=lead.owner_id or getattr(actor, 'id', 0) or 0,
                belong_did=lead.department_id or 0,
            )

        if contact is None:
            contact = Contact.objects.create(
                customer=customer,
                contact_person=_display_text(lead.contact_name),
                phone=identity.phone,
                email=identity.email or None,
                position=_display_text(lead.position) or None,
                is_primary=not customer.contacts.filter(is_primary=True).exists(),
            )

        opportunity = None
        if initial_opportunity is not None:
            opportunity = Opportunity.objects.create(
                customer=customer,
                primary_contact=contact,
                source_lead=lead,
                pipeline=initial_opportunity.pipeline,
                stage=initial_opportunity.stage,
                name=_display_text(initial_opportunity.name),
                owner=lead.owner or actor,
                department=lead.department,
                amount=initial_opportunity.amount,
                probability=initial_opportunity.stage.probability,
                expected_close_date=initial_opportunity.expected_close_date,
                description=initial_opportunity.description,
                stage_entered_at=timezone.now(),
            )

        converted_at = timezone.now()
        lead.status = Lead.Status.CONVERTED
        lead.converted_at = converted_at
        lead.converted_customer = customer
        lead.converted_contact = contact
        lead.last_activity_at = converted_at
        lead.save()
        CRMAuditLog.objects.create(
            actor=actor,
            object_type='crm.lead',
            object_id=str(lead.id),
            action='lead_converted',
            before_data={'status': previous_status},
            after_data={
                'status': Lead.Status.CONVERTED,
                'customer_id': customer.id,
                'contact_id': contact.id,
                'opportunity_id': opportunity.id if opportunity else None,
            },
            source='crm.lead_conversion_service',
        )
        return LeadConversionResult(lead, customer, contact, opportunity)
