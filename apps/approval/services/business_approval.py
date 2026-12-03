import json

from django.db import transaction
from django.db.models import Q
from django.core.exceptions import ObjectDoesNotExist
from django.utils import timezone

from apps.approval.models import Approval, ApprovalRecord
from apps.approval.services.default_flows import WORKFORCE_APPROVALS, ensure_default_flows


def approvals_for_scope(user, scope, *, business_type=None):
    queryset = Approval.objects.select_related('flow').all()
    if business_type:
        queryset = queryset.filter(business_type=business_type)
    if scope in ('submitted', 'created', 'my'):
        return queryset.filter(applicant_id=user.pk)
    if scope == 'pending':
        return queryset.filter(tasks__handler=user, tasks__status='pending').distinct()
    if scope == 'reviewed':
        return queryset.filter(
            Q(records__handler=user) | Q(tasks__handler=user, tasks__status='completed')
        ).distinct()
    if scope == 'cc':
        ids = [
            approval_id for approval_id, cc_user_ids in queryset.values_list('pk', 'cc_user_ids')
            if user.pk in (cc_user_ids or [])
        ]
        return queryset.filter(pk__in=ids)
    return queryset


def business_record_ids_for_scope(user, business_type, scope):
    return list(approvals_for_scope(
        user, scope, business_type=business_type
    ).values_list('business_id', flat=True))


def _record_title(record):
    return str(getattr(record, 'name', '') or getattr(record, 'code', '') or record)


def _sync_legacy_fields(record, approval):
    status_map = {0: 0, 1: 1, 2: 2, 3: 3, 4: 4}
    update_fields = []
    values = {
        'approval_id': approval.pk,
        'check_status': status_map.get(approval.status, 0),
        'check_flow_id': approval.flow_id or 0,
        'check_step_sort': approval.current_step_order or 0,
        'check_uids': ','.join(str(value) for value in approval.tasks.filter(
            status='pending', handler_id__isnull=False
        ).values_list('handler_id', flat=True)),
        'check_history_uids': ','.join(str(value) for value in approval.records.filter(
            handler_id__isnull=False
        ).values_list('handler_id', flat=True).distinct()),
        'check_copy_uids': ','.join(str(value) for value in (approval.cc_user_ids or [])),
    }
    if approval.status == 2 and hasattr(record, 'check_time'):
        values['check_time'] = int(timezone.now().timestamp())
    for field, value in values.items():
        if hasattr(record, field) and getattr(record, field) != value:
            setattr(record, field, value)
            update_fields.append(field)
    if update_fields:
        record.save(update_fields=update_fields)


def sync_business_record(approval):
    relations = {
        'sales_contract': 'sales_contract_record',
        'purchase_contract': 'purchase_contract_record',
        'reimbursement': 'reimbursement_record',
        'logistics_supplier_contract': 'supplier_framework_revision',
    }
    relation = relations.get(approval.business_type)
    if not relation:
        if approval.business_type == 'overdue_fulfillment' and approval.status in (2, 3):
            from apps.inventory.fulfillment import complete_overdue_fulfillment_approval
            complete_overdue_fulfillment_approval(approval)
        return None
    try:
        record = getattr(approval, relation)
    except (AttributeError, ObjectDoesNotExist):
        return None
    _sync_legacy_fields(record, approval)
    if approval.business_type == 'logistics_supplier_contract':
        contract = record.contract
        if contract.approval_id == approval.pk:
            contract.status = {0: 'draft', 1: 'pending', 2: 'approved', 3: 'rejected', 4: 'draft'}.get(approval.status, 'draft')
            contract.approved_file = record.approved_file.name if approval.status == 2 else ''
            contract.save(update_fields=['status', 'approved_file', 'updated_at'])
    if approval.business_type == 'reimbursement' and approval.status == 2:
        from apps.finance.services import FinanceLinkageService

        FinanceLinkageService.ensure_expense_payable(record)
    return record


@transaction.atomic
def submit_business_record(record, business_type, applicant, *, cc_user_ids=None, content=None):
    from apps.approval.views import _ensure_initial_tasks

    flow = ensure_default_flows()[business_type]
    if not flow.is_active:
        raise ValueError('默认业务审批流程已停用，请先启用后再提交')
    approval, created = Approval.objects.get_or_create(
        business_type=business_type,
        business_id=record.pk,
        defaults={
            'title': f'{flow.name}：{_record_title(record)}',
            'flow': flow,
            'applicant_id': applicant.pk,
            'status': 1,
            'content': content or json.dumps({'business_id': record.pk}, ensure_ascii=False),
            'cc_user_ids': list(dict.fromkeys(cc_user_ids or [])),
        },
    )
    if not created and approval.status not in (0, 3, 4):
        _sync_legacy_fields(record, approval)
        return approval
    if not created:
        approval.flow = flow
        approval.applicant_id = applicant.pk
        approval.status = 1
        approval.current_step_order = 1
        approval.cc_user_ids = list(dict.fromkeys(cc_user_ids or approval.cc_user_ids or []))
        approval.save(update_fields=[
            'flow', 'applicant_id', 'status', 'current_step_order', 'cc_user_ids', 'update_time'
        ])
    _ensure_initial_tasks(approval)
    if business_type == 'logistics_supplier_contract':
        if approval.status != 1 or not approval.tasks.filter(status='pending', handler__groups__name='物流经理', handler__is_active=True).exists():
            raise ValueError('未配置有效的物流经理审批人，请先配置物流经理角色及审批节点')
    _sync_legacy_fields(record, approval)
    return approval


@transaction.atomic
def process_business_approval(approval, user, action, comment=''):
    from apps.approval.views import _activate_next_steps, _cancel_pending_tasks

    approval = Approval.objects.select_for_update().get(pk=approval.pk)
    if approval.business_type in WORKFORCE_APPROVALS and (approval.status != 1 or approval.applicant_id == user.pk):
        raise PermissionError('只能处理他人提交的待审批申请')
    if approval.business_type == 'logistics_supplier_contract':
        revision = approval.supplier_framework_revision
        if approval.status != 1 or revision.contract.approval_id != approval.pk:
            raise ValueError('当前版本未在审批中，请刷新页面')
        if not user.is_active or not user.groups.filter(name='物流经理').exists():
            raise PermissionError('仅物流经理可处理该审批')
        if action == 'approve' and not revision.approved_file:
            raise ValueError('请先上传当前版本的最终归档文件')
    task = approval.tasks.select_related('step').filter(
        handler=user, status='pending'
    ).order_by('created_at', 'id').first()
    if not task:
        raise PermissionError('当前用户没有待处理审批任务')
    if action not in ('approve', 'reject'):
        raise ValueError('业务审批仅支持通过或拒绝')
    now = timezone.now()
    task.status = 'completed'
    task.result = action
    task.comment = comment
    task.completed_at = now
    task.save(update_fields=['status', 'result', 'comment', 'completed_at', 'updated_at'])
    if action == 'reject':
        _cancel_pending_tasks(approval, 'reject', now)
        approval.status = 3
        approval.current_step_order = 0
        approval.save(update_fields=['status', 'current_step_order', 'update_time'])
    else:
        pending = approval.tasks.filter(step=task.step, status='pending')
        if task.step.approval_mode in ('single', 'any') or task.step.step_type == 'orsign':
            pending.update(status='cancelled', result='cancelled', completed_at=now, updated_at=now)
            _activate_next_steps(approval, task.step)
        elif not pending.exists():
            _activate_next_steps(approval, task.step)
    ApprovalRecord.objects.create(
        approval=approval,
        step_order=task.step.step_order,
        step_name=task.step.step_name,
        action=action,
        comment=comment,
        handler=user,
    )
    approval.refresh_from_db()
    sync_business_record(approval)
    return approval
