"""Transactional lifecycle operations for B2B sales leads."""
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
import hashlib
import re
from uuid import uuid4
from typing import Optional

from django.contrib.auth import get_user_model
from django.db import IntegrityError, connection, transaction
from django.db.models import Max
from django.db.transaction import TransactionManagementError
from django.utils import timezone

from apps.crm.models import (
    CRMAuditLog,
    Competitor,
    Lead,
    Opportunity,
    OpportunityCompetitor,
    OpportunityProduct,
    OpportunityStage,
    OpportunityStageHistory,
    OptimisticLockError,
    Quote,
    QuoteLine,
    QuoteVersion,
    SalesActivity,
    SalesPipeline,
)
from apps.customer.models import Contact, Customer, CustomerContract, CustomerOrder
from apps.department.models import Department

from .events import publish_event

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


class OpportunityLifecycleError(Exception):
    """Raised when a sales opportunity violates a lifecycle business rule."""


class QuoteLifecycleError(Exception):
    """Raised when a quote action violates the B2B revenue lifecycle."""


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
            opportunity = create_opportunity(
                customer=customer,
                primary_contact=contact,
                source_lead=lead,
                pipeline=initial_opportunity.pipeline,
                stage=initial_opportunity.stage,
                name=_display_text(initial_opportunity.name),
                owner=lead.owner or actor,
                department=lead.department,
                amount=initial_opportunity.amount,
                expected_close_date=initial_opportunity.expected_close_date,
                description=initial_opportunity.description,
                actor=actor,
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


_DEFAULT_PIPELINE_CODE = 'enterprise-b2b-default'
_DEFAULT_PIPELINE_STAGES = (
    ('discovery', '需求发现', 1, Decimal('10.00'), OpportunityStage.StageType.OPEN, {}),
    (
        'qualification', '需求确认', 2, Decimal('25.00'), OpportunityStage.StageType.OPEN,
        {'require_primary_contact': True},
    ),
    (
        'proposal', '方案报价', 3, Decimal('50.00'), OpportunityStage.StageType.OPEN,
        {'require_primary_contact': True, 'require_products': True, 'required_fields': ['expected_close_date']},
    ),
    (
        'negotiation', '商务谈判', 4, Decimal('75.00'), OpportunityStage.StageType.OPEN,
        {'require_primary_contact': True, 'require_products': True, 'required_fields': ['decision_criteria', 'procurement_process']},
    ),
    ('won', '赢单', 5, Decimal('100.00'), OpportunityStage.StageType.WON, {}),
    ('lost', '输单', 6, Decimal('0.00'), OpportunityStage.StageType.LOST, {}),
)


def _nonempty(value):
    return bool(value and str(value).strip())


def _validate_saved_instance(instance, field_name, model=None):
    if instance is None or not getattr(instance, 'pk', None):
        raise OpportunityLifecycleError(f'{field_name}必须是已保存的对象')
    if model is not None and not isinstance(instance, model):
        raise OpportunityLifecycleError(f'{field_name}类型不正确')


def _locked_opportunity(opportunity_id):
    try:
        return Opportunity.objects.select_for_update().get(
            pk=opportunity_id, deleted_at__isnull=True
        )
    except Opportunity.DoesNotExist as exc:
        raise OpportunityLifecycleError('商机不存在或已删除') from exc


def _create_event(*, event_type, opportunity, idempotency_key, payload):
    return publish_event(
        event_type=event_type,
        aggregate_type='crm.opportunity',
        aggregate_id=str(opportunity.id),
        payload=payload,
        idempotency_key=idempotency_key,
    )


def _audit_opportunity(*, opportunity, actor, action, before_data, after_data):
    return CRMAuditLog.objects.create(
        actor=actor,
        object_type='crm.opportunity',
        object_id=str(opportunity.id),
        action=action,
        before_data=before_data,
        after_data=after_data,
        source='crm.opportunity_service',
    )


def create_default_pipeline(*, actor=None):
    """Create the one private-deployment B2B sales process exactly once."""
    with transaction.atomic():
        pipeline, _ = SalesPipeline.objects.get_or_create(
            code=_DEFAULT_PIPELINE_CODE,
            defaults={
                'name': '企业 B2B 销售流程',
                'is_default': True,
                'is_active': True,
                'sort_order': 0,
                'created_by': actor,
            },
        )
        if pipeline.deleted_at:
            raise OpportunityLifecycleError('默认销售流程已删除，不能自动复用')
        if not pipeline.is_default:
            pipeline.is_default = True
            pipeline.save(update_fields=['is_default', 'updated_at'])
        for code, name, sort_order, probability, stage_type, requirements in _DEFAULT_PIPELINE_STAGES:
            OpportunityStage.objects.get_or_create(
                pipeline=pipeline,
                code=code,
                defaults={
                    'name': name,
                    'sort_order': sort_order,
                    'probability': probability,
                    'stage_type': stage_type,
                    'entry_requirements': requirements,
                },
            )
        return pipeline


def _locked_create_context(customer, primary_contact, pipeline, stage, owner, department):
    _validate_saved_instance(customer, '客户', Customer)
    _validate_saved_instance(pipeline, '销售流程', SalesPipeline)
    _validate_saved_instance(stage, '商机阶段', OpportunityStage)
    user_model = get_user_model()
    _validate_saved_instance(owner, '负责人', user_model)
    if department is not None:
        _validate_saved_instance(department, '所属部门', Department)
    if primary_contact is not None:
        _validate_saved_instance(primary_contact, '主要联系人', Contact)

    try:
        locked_customer = Customer.objects.select_for_update().get(
            pk=customer.pk, delete_time=0
        )
    except Customer.DoesNotExist as exc:
        raise OpportunityLifecycleError('客户不存在或已删除') from exc
    try:
        locked_pipeline = SalesPipeline.objects.select_for_update().get(
            pk=pipeline.pk, deleted_at__isnull=True, is_active=True
        )
        locked_stage = OpportunityStage.objects.select_for_update().get(
            pk=stage.pk, deleted_at__isnull=True
        )
    except (SalesPipeline.DoesNotExist, OpportunityStage.DoesNotExist) as exc:
        raise OpportunityLifecycleError('销售流程或阶段不存在、已删除或未启用') from exc
    if locked_stage.pipeline_id != locked_pipeline.id:
        raise OpportunityLifecycleError('商机阶段必须属于所选销售流程')
    if locked_stage.stage_type != OpportunityStage.StageType.OPEN:
        raise OpportunityLifecycleError('新建商机必须从进行中阶段开始')
    try:
        locked_owner = user_model._default_manager.select_for_update().get(pk=owner.pk)
    except user_model.DoesNotExist as exc:
        raise OpportunityLifecycleError('负责人不存在') from exc
    if hasattr(locked_owner, 'status') and locked_owner.status != 1:
        raise OpportunityLifecycleError('负责人状态不可用')
    if hasattr(locked_owner, 'is_active') and not locked_owner.is_active:
        raise OpportunityLifecycleError('负责人状态不可用')
    locked_department = None
    if department is not None:
        try:
            locked_department = Department.objects.select_for_update().get(pk=department.pk)
        except Department.DoesNotExist as exc:
            raise OpportunityLifecycleError('所属部门不存在') from exc
        if hasattr(locked_department, 'status') and locked_department.status != 1:
            raise OpportunityLifecycleError('所属部门状态不可用')
        if hasattr(locked_department, 'is_active') and not locked_department.is_active:
            raise OpportunityLifecycleError('所属部门状态不可用')
    locked_contact = None
    if primary_contact is not None:
        try:
            locked_contact = Contact.objects.select_for_update().get(
                pk=primary_contact.pk, customer_id=locked_customer.id
            )
        except Contact.DoesNotExist as exc:
            raise OpportunityLifecycleError('主要联系人必须属于商机客户') from exc
    return (
        locked_customer, locked_contact, locked_pipeline, locked_stage,
        locked_owner, locked_department,
    )


def create_opportunity(
    *, customer, primary_contact=None, source_lead=None, pipeline, stage, owner,
    department=None, name,
    amount=Decimal('0.00'), expected_close_date=None, description='', actor=None, now=None,
):
    """Create a B2B opportunity with its immutable initial lifecycle trace."""
    if not _nonempty(name):
        raise OpportunityLifecycleError('商机名称不能为空')
    now = now or timezone.now()
    with transaction.atomic():
        customer, primary_contact, pipeline, stage, owner, department = _locked_create_context(
            customer, primary_contact, pipeline, stage, owner, department
        )
        opportunity = Opportunity.objects.create(
            customer=customer,
            primary_contact=primary_contact,
            source_lead=source_lead,
            pipeline=pipeline,
            stage=stage,
            owner=owner,
            department=department,
            name=_display_text(name),
            amount=Decimal(str(amount)),
            probability=stage.probability,
            expected_close_date=expected_close_date,
            description=description or '',
            stage_entered_at=now,
        )
        OpportunityStageHistory.objects.create(
            opportunity=opportunity,
            from_stage=None,
            to_stage=stage,
            changed_by=actor,
            duration_seconds=0,
            amount=opportunity.amount,
            probability=opportunity.probability,
            expected_close_date=opportunity.expected_close_date,
            reason='初始阶段',
        )
        _create_event(
            event_type='opportunity.created',
            opportunity=opportunity,
            idempotency_key=f'opportunity:{opportunity.id}:created',
            payload={'stage_id': stage.id, 'owner_id': owner.id},
        )
        _audit_opportunity(
            opportunity=opportunity,
            actor=actor,
            action='opportunity_created',
            before_data={},
            after_data={'stage_id': stage.id, 'amount': str(opportunity.amount)},
        )
        return opportunity


_STAGE_REQUIRED_FIELD_WHITELIST = frozenset({
    'name', 'amount', 'currency', 'expected_close_date', 'description',
    'decision_criteria', 'procurement_process', 'risk_summary',
})


def _validate_stage_entry(opportunity, target_stage, *, proposed_values=None):
    requirements = target_stage.entry_requirements or {}
    if not isinstance(requirements, dict):
        raise OpportunityLifecycleError('阶段进入要求必须是结构化对象')
    required_fields = requirements.get('required_fields', [])
    if not isinstance(required_fields, (list, tuple)):
        raise OpportunityLifecycleError('阶段必填字段必须配置为列表')
    if any(not isinstance(field_name, str) for field_name in required_fields):
        raise OpportunityLifecycleError('阶段必填字段只能使用业务字段名称')
    unsupported = set(required_fields) - _STAGE_REQUIRED_FIELD_WHITELIST
    if unsupported:
        raise OpportunityLifecycleError(
            '阶段配置包含非业务字段: ' + ', '.join(sorted(unsupported))
        )
    proposed_values = proposed_values or {}
    missing = []
    for field_name in required_fields:
        value = proposed_values.get(field_name, getattr(opportunity, field_name))
        if not _nonempty(value):
            missing.append(field_name)
    if requirements.get('require_primary_contact') and not opportunity.primary_contact_id:
        missing.append('primary_contact')
    if requirements.get('require_products') and not OpportunityProduct.active.filter(
        opportunity_id=opportunity.id
    ).exists():
        missing.append('products')
    if missing:
        raise OpportunityLifecycleError(
            '进入该阶段缺少: ' + ', '.join(missing)
            + '；请先通过 optimistic_update 保存业务字段后再迁移'
        )


def _locked_target_stage(opportunity, target_stage):
    _validate_saved_instance(target_stage, '目标阶段', OpportunityStage)
    try:
        locked_stage = OpportunityStage.objects.select_for_update().get(
            pk=target_stage.pk, deleted_at__isnull=True
        )
    except OpportunityStage.DoesNotExist as exc:
        raise OpportunityLifecycleError('目标阶段不存在或已删除') from exc
    if locked_stage.pipeline_id != opportunity.pipeline_id:
        raise OpportunityLifecycleError('目标阶段必须属于商机销售流程')
    return locked_stage


def _transition_locked(
    opportunity, *, target_stage, expected_version, actor, reason='', now=None,
    expected_close_date=None, allow_terminal=False, extra_changes=None,
    event_type='opportunity.stage_changed', audit_action='opportunity_stage_changed',
):
    if opportunity.version != expected_version:
        raise OptimisticLockError('商机版本已过期')
    try:
        SalesPipeline.objects.select_for_update().get(
            pk=opportunity.pipeline_id, deleted_at__isnull=True, is_active=True
        )
    except SalesPipeline.DoesNotExist as exc:
        raise OpportunityLifecycleError('商机销售流程已停用或删除') from exc
    target_stage = _locked_target_stage(opportunity, target_stage)
    if opportunity.stage_id == target_stage.id:
        raise OpportunityLifecycleError('商机已经处于目标阶段')
    if opportunity.stage.stage_type != OpportunityStage.StageType.OPEN:
        raise OpportunityLifecycleError('已关闭商机不能继续迁移')
    if target_stage.stage_type != OpportunityStage.StageType.OPEN and not allow_terminal:
        raise OpportunityLifecycleError('请通过赢单或输单服务关闭商机')
    proposed_values = {}
    if expected_close_date is not None:
        proposed_values['expected_close_date'] = expected_close_date
    _validate_stage_entry(
        opportunity, target_stage, proposed_values=proposed_values
    )

    now = now or timezone.now()
    prior_stage = opportunity.stage
    prior_entered_at = opportunity.stage_entered_at
    duration_seconds = max(
        int((now - prior_entered_at).total_seconds()), 0
    ) if prior_entered_at else 0
    changes = {
        'stage': target_stage,
        'probability': target_stage.probability,
        'stage_entered_at': now,
    }
    if expected_close_date is not None:
        changes['expected_close_date'] = expected_close_date
    changes.update(extra_changes or {})
    before_data = {
        'stage_id': prior_stage.id,
        'probability': str(opportunity.probability),
        'expected_close_date': str(opportunity.expected_close_date or ''),
    }
    opportunity.optimistic_update(expected_version, **changes)
    OpportunityStageHistory.objects.create(
        opportunity=opportunity,
        from_stage=prior_stage,
        to_stage=target_stage,
        changed_by=actor,
        duration_seconds=duration_seconds,
        amount=opportunity.amount,
        probability=opportunity.probability,
        expected_close_date=opportunity.expected_close_date,
        reason=_display_text(reason),
    )
    _create_event(
        event_type=event_type,
        opportunity=opportunity,
        idempotency_key=(
            f'opportunity:{opportunity.id}:stage:{prior_stage.id}:{target_stage.id}:v:{expected_version}'
        ),
        payload={
            'from_stage_id': prior_stage.id,
            'to_stage_id': target_stage.id,
            'version': opportunity.version,
            'reason': _display_text(reason),
        },
    )
    _audit_opportunity(
        opportunity=opportunity,
        actor=actor,
        action=audit_action,
        before_data=before_data,
        after_data={
            'stage_id': target_stage.id,
            'probability': str(opportunity.probability),
            'expected_close_date': str(opportunity.expected_close_date or ''),
        },
    )
    return opportunity


def transition_opportunity(
    opportunity_id, *, target_stage, expected_version, actor=None, reason='', now=None,
    expected_close_date=None,
):
    """Move an open opportunity while preserving optimistic and historical integrity."""
    with transaction.atomic():
        opportunity = _locked_opportunity(opportunity_id)
        return _transition_locked(
            opportunity,
            target_stage=target_stage,
            expected_version=expected_version,
            actor=actor,
            reason=reason,
            now=now,
            expected_close_date=expected_close_date,
        )


def _terminal_stage(opportunity, stage_type):
    stages = list(OpportunityStage.objects.select_for_update().filter(
        pipeline_id=opportunity.pipeline_id,
        stage_type=stage_type,
        deleted_at__isnull=True,
    ))
    if len(stages) != 1:
        raise OpportunityLifecycleError('销售流程必须且只能配置一个对应终态阶段')
    return stages[0]


def _close_opportunity(
    opportunity_id, *, stage_type, expected_version, actor=None, reason='', closed_at=None,
):
    reason = _display_text(reason)
    if not reason:
        raise OpportunityLifecycleError('赢单或输单必须填写原因')
    closed_at = closed_at or timezone.now()
    with transaction.atomic():
        opportunity = _locked_opportunity(opportunity_id)
        terminal_stage = _terminal_stage(opportunity, stage_type)
        if stage_type == OpportunityStage.StageType.WON:
            changes = {
                'forecast_category': Opportunity.ForecastCategory.CLOSED,
                'closed_at': closed_at,
                'won_reason': reason,
                'lost_reason': '',
            }
            event_type, action = 'opportunity.won', 'opportunity_won'
        else:
            changes = {
                'forecast_category': Opportunity.ForecastCategory.CLOSED,
                'closed_at': closed_at,
                'won_reason': '',
                'lost_reason': reason,
            }
            event_type, action = 'opportunity.lost', 'opportunity_lost'
        return _transition_locked(
            opportunity,
            target_stage=terminal_stage,
            expected_version=expected_version,
            actor=actor,
            reason=reason,
            now=closed_at,
            allow_terminal=True,
            extra_changes=changes,
            event_type=event_type,
            audit_action=action,
        )


def mark_opportunity_won(opportunity_id, *, expected_version, actor=None, reason='', closed_at=None):
    return _close_opportunity(
        opportunity_id,
        stage_type=OpportunityStage.StageType.WON,
        expected_version=expected_version,
        actor=actor,
        reason=reason,
        closed_at=closed_at,
    )


def mark_opportunity_lost(opportunity_id, *, expected_version, actor=None, reason='', closed_at=None):
    return _close_opportunity(
        opportunity_id,
        stage_type=OpportunityStage.StageType.LOST,
        expected_version=expected_version,
        actor=actor,
        reason=reason,
        closed_at=closed_at,
    )


def recalculate_opportunity_amount(opportunity_id, *, expected_version, actor=None):
    """Synchronize opportunity amount from active product lines under the same lock."""
    with transaction.atomic():
        opportunity = _locked_opportunity(opportunity_id)
        if opportunity.version != expected_version:
            raise OptimisticLockError('商机版本已过期')
        before_amount = opportunity.amount
        Opportunity._sync_locked_product_amounts(
            {opportunity.id}, using=opportunity._state.db
        )
        opportunity.refresh_from_db()
        _create_event(
            event_type='opportunity.amount_recalculated',
            opportunity=opportunity,
            idempotency_key=f'opportunity:{opportunity.id}:amount:v:{expected_version}',
            payload={'previous_amount': str(before_amount), 'amount': str(opportunity.amount)},
        )
        _audit_opportunity(
            opportunity=opportunity,
            actor=actor,
            action='opportunity_amount_recalculated',
            before_data={'amount': str(before_amount)},
            after_data={'amount': str(opportunity.amount)},
        )
        return opportunity


def add_or_update_opportunity_competitor(
    opportunity_id, *, competitor, status='', influence='', notes='', actor=None,
):
    """Maintain one active competitor relationship and restore a prior soft-deleted row."""
    _validate_saved_instance(competitor, '竞争对手', Competitor)
    with transaction.atomic():
        opportunity = _locked_opportunity(opportunity_id)
        try:
            competitor = Competitor.objects.select_for_update().get(
                pk=competitor.pk, deleted_at__isnull=True, is_active=True
            )
        except Competitor.DoesNotExist as exc:
            raise OpportunityLifecycleError('竞争对手不存在、已删除或未启用') from exc
        relation = OpportunityCompetitor.objects.select_for_update().filter(
            opportunity_id=opportunity.id, competitor_id=competitor.id
        ).first()
        if relation is None:
            try:
                with transaction.atomic():
                    relation = OpportunityCompetitor.objects.create(
                        opportunity=opportunity,
                        competitor=competitor,
                        status=_display_text(status),
                        influence=_display_text(influence),
                        notes=notes or '',
                    )
            except IntegrityError:
                relation = OpportunityCompetitor.objects.select_for_update().get(
                    opportunity_id=opportunity.id, competitor_id=competitor.id,
                    deleted_at__isnull=True,
                )
        else:
            if relation.deleted_at is not None:
                relation.restore()
            relation.status = _display_text(status)
            relation.influence = _display_text(influence)
            relation.notes = notes or ''
            relation.save(update_fields=['status', 'influence', 'notes'])
        _audit_opportunity(
            opportunity=opportunity,
            actor=actor,
            action='opportunity_competitor_upserted',
            before_data={},
            after_data={'competitor_id': competitor.id, 'relationship_id': relation.id},
        )
        return relation


def opportunity_risk_signals(opportunity, *, now=None):
    """Return deterministic, explainable risk evidence without mutating CRM state."""
    _validate_saved_instance(opportunity, '商机', Opportunity)
    if (
        opportunity.deleted_at is not None
        or opportunity.stage.stage_type != OpportunityStage.StageType.OPEN
        or opportunity.forecast_category == Opportunity.ForecastCategory.CLOSED
    ):
        return []
    now = now or timezone.now()
    signals = []
    if opportunity.expected_close_date and opportunity.expected_close_date < now.date():
        signals.append({
            'code': 'overdue_expected_close', 'severity': 'high',
            'message': '预计成交日期已逾期',
            'evidence': {'expected_close_date': opportunity.expected_close_date.isoformat()},
        })
    last_activity_at = SalesActivity.active.filter(opportunity_id=opportunity.id).aggregate(
        last_activity_at=Max('occurred_at')
    )['last_activity_at']
    stale_before = now - timedelta(days=14)
    if last_activity_at is None or last_activity_at < stale_before:
        signals.append({
            'code': 'stale_activity', 'severity': 'medium',
            'message': '商机长期没有有效销售活动',
            'evidence': {
                'last_activity_at': last_activity_at.isoformat() if last_activity_at else None,
                'stale_after_days': 14,
            },
        })
    stage_limit = opportunity.stage.sla_days or 14
    if opportunity.stage_entered_at and opportunity.stage_entered_at < now - timedelta(days=stage_limit):
        signals.append({
            'code': 'stage_stalled', 'severity': 'medium',
            'message': '商机在当前阶段停留超过 SLA',
            'evidence': {
                'stage_code': opportunity.stage.code,
                'stage_entered_at': opportunity.stage_entered_at.isoformat(),
                'sla_days': stage_limit,
            },
        })
    if opportunity.probability <= Decimal('25.00') and opportunity.amount >= Decimal('100000.00'):
        signals.append({
            'code': 'low_probability_high_amount', 'severity': 'high',
            'message': '低赢单概率商机金额较高',
            'evidence': {'probability': str(opportunity.probability), 'amount': str(opportunity.amount)},
        })
    if not opportunity.primary_contact_id:
        signals.append({
            'code': 'missing_primary_contact', 'severity': 'high',
            'message': '商机缺少主要联系人',
            'evidence': {},
        })
    if not OpportunityProduct.active.filter(opportunity_id=opportunity.id).exists():
        signals.append({
            'code': 'missing_products', 'severity': 'medium',
            'message': '商机尚未关联有效产品',
            'evidence': {},
        })
    return signals


_QUOTE_MUTABLE_STATUS = 'draft'


def _locked_quote(quote_id):
    try:
        return Quote.objects.select_for_update().select_related(
            'opportunity', 'customer'
        ).get(pk=quote_id, deleted_at__isnull=True)
    except Quote.DoesNotExist as exc:
        raise QuoteLifecycleError('报价单不存在或已删除') from exc


def _quote_snapshot(quote):
    """Build a JSON-safe immutable commercial snapshot for approval evidence."""
    lines = list(QuoteLine.active.filter(quote_id=quote.id).order_by('line_no', 'id'))
    return {
        'quote_id': quote.id,
        'quote_number': quote.quote_number,
        'version_no': quote.version_no,
        'opportunity_id': quote.opportunity_id,
        'customer_id': quote.customer_id,
        'currency': quote.currency,
        'valid_until': quote.valid_until.isoformat() if quote.valid_until else None,
        'subtotal': str(quote.subtotal),
        'discount_amount': str(quote.discount_amount),
        'tax_amount': str(quote.tax_amount),
        'total_amount': str(quote.total_amount),
        'terms': quote.terms,
        'notes': quote.notes,
        'lines': [
            {
                'line_no': line.line_no,
                'product_name': line.product_name,
                'product_code': line.product_code,
                'spec': line.spec,
                'unit': line.unit,
                'quantity': str(line.quantity),
                'unit_price': str(line.unit_price),
                'cost_price': str(line.cost_price),
                'discount_rate': str(line.discount_rate),
                'tax_rate': str(line.tax_rate),
                'subtotal': str(line.subtotal),
                'discount_amount': str(line.discount_amount),
                'tax_amount': str(line.tax_amount),
                'line_total': str(line.line_total),
            }
            for line in lines
        ],
    }


def _audit_quote(*, quote, actor, action, before_data=None, after_data=None):
    CRMAuditLog.objects.create(
        actor=actor,
        object_type='crm.quote',
        object_id=str(quote.id),
        action=action,
        before_data=before_data or {},
        after_data=after_data or {},
        source='crm.quote',
    )


def _decimal(value, field_name, *, default=None):
    if value in (None, ''):
        if default is not None:
            return default
        raise QuoteLifecycleError(f'{field_name}不能为空')
    try:
        return Decimal(str(value))
    except Exception as exc:
        raise QuoteLifecycleError(f'{field_name}必须是有效数字') from exc


def create_quote(opportunity_id, *, actor, valid_until=None, currency='CNY', terms='', notes=''):
    """Create a draft quote tied to a visible B2B opportunity."""
    if not getattr(actor, 'pk', None):
        raise QuoteLifecycleError('报价创建人必须是已保存的用户')
    if valid_until is not None and not isinstance(valid_until, date):
        raise QuoteLifecycleError('报价有效期格式无效')
    currency = str(currency or 'CNY').upper().strip()
    if len(currency) != 3 or not currency.isalpha():
        raise QuoteLifecycleError('报价币种必须是三位字母代码')
    with transaction.atomic():
        opportunity = _locked_opportunity(opportunity_id)
        quote = Quote.objects.create(
            quote_number=f'CRM-Q-{opportunity.id}-{uuid4().hex[:12].upper()}',
            opportunity=opportunity,
            customer=opportunity.customer,
            currency=currency,
            valid_until=valid_until,
            terms=_display_text(terms),
            notes=_display_text(notes),
            created_by=actor,
        )
        _audit_quote(
            quote=quote, actor=actor, action='quote_created',
            after_data={'opportunity_id': opportunity.id, 'customer_id': quote.customer_id},
        )
        publish_event(
            event_type='quote.created', aggregate_type='crm.quote', aggregate_id=str(quote.id),
            idempotency_key=f'quote.created:{quote.id}',
            payload={'quote_id': quote.id, 'opportunity_id': opportunity.id},
        )
    return quote


def add_quote_line(
    quote_id, *, actor, product_name, quantity=Decimal('1.00'), unit_price=Decimal('0.00'),
    cost_price=Decimal('0.00'), discount_rate=Decimal('0.00'), tax_rate=Decimal('0.00'),
    product_code='', spec='', unit='', list_price=None,
):
    """Add a commercial line while the quote remains editable."""
    if not getattr(actor, 'pk', None):
        raise QuoteLifecycleError('报价操作人必须是已保存的用户')
    product_name = _display_text(product_name)
    if not product_name:
        raise QuoteLifecycleError('报价产品名称不能为空')
    quantity = _decimal(quantity, '数量')
    unit_price = _decimal(unit_price, '成交单价')
    cost_price = _decimal(cost_price, '成本单价', default=Decimal('0.00'))
    discount_rate = _decimal(discount_rate, '折扣率', default=Decimal('0.00'))
    tax_rate = _decimal(tax_rate, '税率', default=Decimal('0.00'))
    list_price = _decimal(list_price, '目录单价', default=unit_price)
    if quantity <= 0:
        raise QuoteLifecycleError('数量必须大于零')
    if min(unit_price, cost_price, list_price) < 0:
        raise QuoteLifecycleError('报价金额不能小于零')
    if not Decimal('0') <= discount_rate <= Decimal('100'):
        raise QuoteLifecycleError('折扣率必须在 0 到 100 之间')
    if not Decimal('0') <= tax_rate <= Decimal('100'):
        raise QuoteLifecycleError('税率必须在 0 到 100 之间')
    if unit_price < cost_price:
        raise QuoteLifecycleError('成交单价不得低于成本单价')
    with transaction.atomic():
        quote = _locked_quote(quote_id)
        if quote.status != _QUOTE_MUTABLE_STATUS:
            raise QuoteLifecycleError('已提交报价不允许修改报价明细')
        line_no = (QuoteLine.active.filter(quote_id=quote.id).aggregate(
            maximum=Max('line_no')
        )['maximum'] or 0) + 1
        line = QuoteLine.objects.create(
            quote=quote, line_no=line_no, product_name=product_name,
            product_code=_display_text(product_code), spec=_display_text(spec), unit=_display_text(unit),
            quantity=quantity, unit_price=unit_price, list_price=list_price, cost_price=cost_price,
            discount_rate=discount_rate, tax_rate=tax_rate,
        )
        quote.refresh_from_db()
        _audit_quote(
            quote=quote, actor=actor, action='quote_line_added',
            after_data={'line_id': line.id, 'line_no': line.line_no, 'line_total': str(line.line_total)},
        )
    return line


def submit_quote(quote_id, *, actor):
    """Freeze the current quote into an append-only version and request approval."""
    with transaction.atomic():
        quote = _locked_quote(quote_id)
        if quote.status in ('submitted', 'approved', 'sent', 'accepted'):
            return quote
        if quote.status != _QUOTE_MUTABLE_STATUS:
            raise QuoteLifecycleError('当前报价状态不能提交审批')
        if quote.valid_until and quote.valid_until < date.today():
            raise QuoteLifecycleError('已过有效期的报价不能提交')
        if not QuoteLine.active.filter(quote_id=quote.id).exists():
            raise QuoteLifecycleError('报价至少需要一条有效明细')
        quote.refresh_from_db()
        QuoteVersion.objects.create(
            quote=quote, version_no=quote.version_no, snapshot=_quote_snapshot(quote),
            created_by=actor, change_reason='提交审批',
        )
        from .commercial import evaluate_cpq_approvals
        evaluate_cpq_approvals(quote=quote, actor=actor)
        quote.status = 'submitted'
        quote.approval_status = 'pending'
        quote.save(update_fields=['status', 'approval_status', 'updated_at'])
        _audit_quote(quote=quote, actor=actor, action='quote_submitted', after_data={'version_no': quote.version_no})
        publish_event(
            event_type='quote.submitted', aggregate_type='crm.quote', aggregate_id=str(quote.id),
            idempotency_key=f'quote.submitted:{quote.id}:v:{quote.version_no}',
            payload={'quote_id': quote.id, 'version_no': quote.version_no, 'total_amount': str(quote.total_amount)},
        )
    return quote


def approve_quote(quote_id, *, actor):
    with transaction.atomic():
        quote = _locked_quote(quote_id)
        if quote.status != 'submitted':
            return quote
        if quote.cpq_approvals.filter(deleted_at__isnull=True, status='pending').exists():
            raise QuoteLifecycleError('报价仍有待处理的CPQ商业审批')
        if quote.cpq_approvals.filter(deleted_at__isnull=True, status='rejected').exists():
            raise QuoteLifecycleError('报价存在已拒绝的CPQ商业审批')
        quote.status = 'approved'
        quote.approval_status = 'approved'
        quote.approved_by = actor
        quote.save(update_fields=['status', 'approval_status', 'approved_by', 'updated_at'])
        _audit_quote(quote=quote, actor=actor, action='quote_approved', after_data={'approved_by': getattr(actor, 'id', None)})
        publish_event(
            event_type='quote.approved', aggregate_type='crm.quote', aggregate_id=str(quote.id),
            idempotency_key=f'quote.approved:{quote.id}:v:{quote.version_no}',
            payload={'quote_id': quote.id, 'version_no': quote.version_no},
        )
    return quote


def reject_quote(quote_id, *, actor, reason):
    reason = _display_text(reason)
    if not reason:
        raise QuoteLifecycleError('驳回报价必须填写原因')
    with transaction.atomic():
        quote = _locked_quote(quote_id)
        if quote.status != 'submitted':
            return quote
        quote.status = 'rejected'
        quote.approval_status = 'rejected'
        quote.notes = '\n'.join(filter(None, [quote.notes, f'审批驳回：{reason}']))
        quote.save(update_fields=['status', 'approval_status', 'notes', 'updated_at'])
        _audit_quote(quote=quote, actor=actor, action='quote_rejected', after_data={'reason': reason})
        publish_event(
            event_type='quote.rejected', aggregate_type='crm.quote', aggregate_id=str(quote.id),
            idempotency_key=f'quote.rejected:{quote.id}:v:{quote.version_no}',
            payload={'quote_id': quote.id, 'reason': reason},
        )
    return quote


def revise_rejected_quote(quote_id, *, actor):
    """Open a new editable commercial version without altering the rejected snapshot."""
    with transaction.atomic():
        quote = _locked_quote(quote_id)
        if quote.status != 'rejected':
            raise QuoteLifecycleError('只有已驳回报价才能创建修订版本')
        previous_version = quote.version_no
        quote.version_no += 1
        quote.status = _QUOTE_MUTABLE_STATUS
        quote.approval_status = 'pending'
        quote.approved_by = None
        quote.save(update_fields=[
            'version_no', 'status', 'approval_status', 'approved_by', 'updated_at',
        ])
        _audit_quote(
            quote=quote, actor=actor, action='quote_revision_created',
            before_data={'version_no': previous_version},
            after_data={'version_no': quote.version_no},
        )
        publish_event(
            event_type='quote.revision_created', aggregate_type='crm.quote', aggregate_id=str(quote.id),
            idempotency_key=f'quote.revision_created:{quote.id}:v:{quote.version_no}',
            payload={'quote_id': quote.id, 'previous_version_no': previous_version, 'version_no': quote.version_no},
        )
    return quote


def accept_quote(quote_id, *, actor):
    with transaction.atomic():
        quote = _locked_quote(quote_id)
        if quote.status == 'accepted':
            return quote
        if quote.status != 'approved' or quote.approval_status != 'approved':
            raise QuoteLifecycleError('只有已审批报价才能被客户接受')
        if quote.valid_until and quote.valid_until < date.today():
            raise QuoteLifecycleError('已过有效期的报价不能被客户接受')
        quote.status = 'accepted'
        quote.accepted_at = timezone.now()
        quote.save(update_fields=['status', 'accepted_at', 'updated_at'])
        _audit_quote(quote=quote, actor=actor, action='quote_accepted', after_data={'accepted_at': quote.accepted_at.isoformat()})
        publish_event(
            event_type='quote.accepted', aggregate_type='crm.quote', aggregate_id=str(quote.id),
            idempotency_key=f'quote.accepted:{quote.id}:v:{quote.version_no}',
            payload={'quote_id': quote.id, 'total_amount': str(quote.total_amount)},
        )
    return quote


def convert_accepted_quote(quote_id, *, actor):
    """Materialize a single deterministic contract and order for an accepted quote."""
    with transaction.atomic():
        quote = _locked_quote(quote_id)
        if quote.status != 'accepted':
            raise QuoteLifecycleError('只有已接受报价才能转化合同和订单')
        reference = f'CRM-Q-{quote.id}'
        contract, contract_created = CustomerContract.objects.get_or_create(
            contract_number=reference,
            defaults={
                'customer': quote.customer,
                'name': f'{quote.opportunity.name}报价转化合同',
                'amount': quote.total_amount,
                'sign_date': date.today(),
                'status': 'approved',
                'contract_type': 'sales',
                'description': f'由报价单 {quote.quote_number} 自动转化',
                'create_user': actor,
                'auto_generated': True,
            },
        )
        order, order_created = CustomerOrder.objects.get_or_create(
            order_number=reference,
            defaults={
                'customer': quote.customer,
                'contract': contract,
                'product_name': quote.opportunity.name,
                'amount': quote.total_amount,
                'order_date': date.today(),
                'status': 'confirmed',
                'description': f'由报价单 {quote.quote_number} 自动转化',
                'create_user': actor,
                'auto_generated': True,
            },
        )
        from apps.finance.services import FinanceLinkageService

        FinanceLinkageService.ensure_customer_order_account(order)
        _audit_quote(
            quote=quote, actor=actor, action='quote_converted',
            after_data={
                'contract_id': contract.id, 'order_id': order.id,
                'contract_created': contract_created, 'order_created': order_created,
            },
        )
        publish_event(
            event_type='quote.converted', aggregate_type='crm.quote', aggregate_id=str(quote.id),
            idempotency_key=f'quote.converted:{quote.id}',
            payload={'quote_id': quote.id, 'contract_id': contract.id, 'order_id': order.id},
        )
    return contract, order
