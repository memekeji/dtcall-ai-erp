from django.db import transaction

from apps.approval.models import ApprovalFlow, ApprovalStep, ApprovalType


WORKFORCE_APPROVALS = frozenset({'attendance_correction', 'field_visit', 'visitor_appointment'})


DEFAULT_FLOW_DEFINITIONS = {
    'attendance_correction': {
        'name': '考勤补卡审批', 'code': 'DEFAULT_ATTENDANCE_CORRECTION',
        'type_name': '考勤补卡', 'step_name': '部门负责人审批',
    },
    'field_visit': {
        'name': '外出拜访审批', 'code': 'DEFAULT_FIELD_VISIT',
        'type_name': '外出拜访', 'step_name': '部门负责人审批',
    },
    'visitor_appointment': {
        'name': '特殊访客审批', 'code': 'DEFAULT_VISITOR_APPOINTMENT',
        'type_name': '特殊访客', 'step_name': '部门负责人审批',
    },
    'sales_contract': {
        'name': '销售合同审批流程',
        'code': 'DEFAULT_SALES_CONTRACT',
        'type_name': '合同审批',
        'step_name': '部门负责人审批',
    },
    'purchase_contract': {
        'name': '采购合同审批流程',
        'code': 'DEFAULT_PURCHASE_CONTRACT',
        'type_name': '采购审批',
        'step_name': '部门负责人审批',
    },
    'reimbursement': {
        'name': '费用报销审批流程',
        'code': 'DEFAULT_REIMBURSEMENT',
        'type_name': '财务审批',
        'step_name': '部门负责人审批',
    },
    'work_report': {
        'name': '工作汇报审批流程',
        'code': 'DEFAULT_WORK_REPORT',
        'type_name': '工作汇报',
        'step_name': '直属负责人审阅',
    },
    'logistics_supplier_contract': {
        'name': '物流供应商框架合同审批流程',
        'code': 'DEFAULT_LOGISTICS_SUPPLIER_CONTRACT',
        'type_name': '物流合同审批',
        'step_name': '物流经理审批',
    },
    'overdue_fulfillment': {
        'name': '逾期客户配货审批流程',
        'code': 'DEFAULT_OVERDUE_FULFILLMENT',
        'type_name': '逾期配货审批',
        'step_name': '业务经理审批',
    },
    'invoice_request': {
        'name': '开票申请审批流程',
        'code': 'DEFAULT_INVOICE_REQUEST',
        'type_name': '开票审批',
        'step_name': '部门负责人审批',
    },
    'project_approval': {
        'name': '项目立项审批流程',
        'code': 'DEFAULT_PROJECT_APPROVAL',
        'type_name': '立项审批',
        'step_name': '部门负责人审批',
    },
    'oa_request': {
        'name': 'OA审批申请统一流程',
        'code': 'DEFAULT_OA_REQUEST',
        'type_name': 'OA审批',
        'step_name': '部门负责人审批',
    },
}


@transaction.atomic
def ensure_default_flows():
    result = {}
    for sort_order, (business_key, definition) in enumerate(
            DEFAULT_FLOW_DEFINITIONS.items(), start=1):
        approval_type, _ = ApprovalType.objects.get_or_create(
            code=f'DEFAULT_{business_key.upper()}',
            defaults={
                'name': definition['type_name'],
                'description': '系统默认业务审批类型',
                'sort_order': sort_order,
                'is_active': True,
            },
        )
        flow, _ = ApprovalFlow.objects.get_or_create(
            business_key=business_key,
            defaults={
                'name': definition['name'],
                'code': definition['code'],
                'description': '系统初始化的业务审批流程，可修改配置但不能删除。',
                'approval_type': approval_type,
                'is_active': True,
                'is_system_default': True,
                'is_delete_protected': True,
            },
        )
        changed = []
        for field, value in (
            ('is_system_default', True),
            ('is_delete_protected', True),
        ):
            if getattr(flow, field) != value:
                setattr(flow, field, value)
                changed.append(field)
        if changed:
            flow.save(update_fields=changed)
        if not flow.steps.exists():
            ApprovalStep.objects.create(
                flow=flow,
                step_name=definition['step_name'],
                step_order=1,
                step_type='role' if business_key in ('logistics_supplier_contract', 'overdue_fulfillment') else 'department_head',
                action_type='approve' if business_key != 'work_report' else 'review',
                approver_role=(
                    '物流经理' if business_key == 'logistics_supplier_contract' else
                    '业务经理' if business_key == 'overdue_fulfillment' else
                    'department_head'
                ),
                require_comment=True,
                description='请在流程设计器中按组织规则调整审批人和后续节点。',
            )
        result[business_key] = flow
    return result
