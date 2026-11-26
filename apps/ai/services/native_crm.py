"""Audited CRM operations backed by the existing CRM controllers."""

from apps.customer.crm.permissions import lead_scope, opportunity_scope
from apps.customer.crm_forms import LeadForm, QuoteForm
from apps.crm.models import Opportunity, Quote
from apps.ai.services.mcp_finance import form_schema


def obj(properties=None, required=()):
    return {
        'type': 'object',
        'properties': properties or {},
        'required': list(required),
        'additionalProperties': False,
    }


ID = {'type': 'integer', 'minimum': 1}
TEXT = {'type': 'string', 'maxLength': 4000}
PAGE = {
    'page': {'type': 'integer', 'minimum': 1, 'maximum': 100000},
    'limit': {'type': 'integer', 'minimum': 1, 'maximum': 100},
}


def _post(route, permission, label, fields=None, required=(), *, path=None,
          target=None, target_model=None, result_id=None, form_class=None):
    item = {
        'label': label, 'route': route, 'method': 'POST', 'read': False,
        'encoding': 'form' if form_class else 'json',
        'permission': permission, 'input_schema': obj(fields, required),
        'path_schema': obj({path: ID}, (path,)) if path else obj(),
    }
    if target:
        item['target'] = target
    if target_model:
        item.update(target_model=target_model, result_id=result_id)
    if form_class:
        item['form_class'] = form_class
    return item


def _read(route, permission, label, fields=None, *, path=None):
    return {
        'label': label, 'route': route, 'method': 'GET', 'read': True,
        'encoding': 'json', 'permission': permission,
        'input_schema': obj(fields),
        'path_schema': obj({path: ID}, (path,)) if path else obj(),
    }


CRM_VIEW = 'user.view_customer'
CRM_CREATE = 'user.add_customer'
CRM_CHANGE = 'user.change_customer'
ACTIVITY_VIEW = 'user.view_follow_record'
ACTIVITY_CREATE = 'user.add_follow_record'
ACTIVITY_CHANGE = 'user.change_follow_record'
QUOTE_VIEW = 'user.view_customer_order'
QUOTE_CREATE = 'user.add_customer_order'
QUOTE_CHANGE = 'user.change_customer_order'


LEAD_FIELDS = form_schema(LeadForm)
LEAD_FIELDS['required'] = []
LEAD_QUERY = {
    **PAGE,
    'q': {'type': 'string', 'maxLength': 200},
    'status': {'type': 'string', 'enum': ['new', 'assigned', 'contacted', 'nurturing', 'qualified', 'invalid', 'converted']},
    'owner_id': ID,
    'department_id': ID,
}
OPPORTUNITY_QUERY = {
    **PAGE,
    'q': {'type': 'string', 'maxLength': 200},
    'pipeline_id': ID,
}
ACTIVITY_FIELDS = {
    'opportunity_id': ID,
    'activity_type': {'type': 'string', 'enum': ['call', 'email', 'meeting', 'visit', 'demo', 'note']},
    'subject': {'type': 'string', 'minLength': 1, 'maxLength': 255},
    'content': TEXT,
    'occurred_at': {'type': 'string', 'maxLength': 40},
    'duration_minutes': {'type': 'integer', 'minimum': 0, 'maximum': 1440},
}
TASK_FIELDS = {
    'opportunity_id': ID,
    'title': {'type': 'string', 'minLength': 1, 'maxLength': 255},
    'description': TEXT,
    'priority': {'type': 'string', 'enum': ['low', 'normal', 'high', 'urgent']},
    'due_at': {'type': 'string', 'maxLength': 40},
}
STAGE_FIELDS = {
    'stage_id': ID,
    'version': {'type': 'integer', 'minimum': 1},
    'expected_close_date': {'type': 'string', 'maxLength': 20},
    'reason': {'type': 'string', 'maxLength': 1000},
}
QUOTE_LINE_FIELDS = {
    'product_name': {'type': 'string', 'minLength': 1, 'maxLength': 255},
    'quantity': {'type': 'number', 'exclusiveMinimum': 0},
    'unit_price': {'type': 'number', 'minimum': 0},
    'cost_price': {'type': 'number', 'minimum': 0},
    'discount_rate': {'type': 'number', 'minimum': 0, 'maximum': 100},
    'tax_rate': {'type': 'number', 'minimum': 0, 'maximum': 100},
    'product_code': {'type': 'string', 'maxLength': 100},
    'spec': {'type': 'string', 'maxLength': 255},
    'unit': {'type': 'string', 'maxLength': 50},
    'list_price': {'type': ['number', 'null'], 'minimum': 0},
}


OPERATIONS = {
    'crm.lead.list': _read('customer:crm_lead_list_data', CRM_VIEW, '查询销售线索', LEAD_QUERY),
    'crm.lead.create': _post(
        'customer:crm_lead_create', CRM_CREATE, '新增销售线索', LEAD_FIELDS['properties'],
        form_class=LeadForm, target_model='crm.Lead', result_id='data.id',
    ),
    'crm.lead.update': _post(
        'customer:crm_lead_edit', CRM_CHANGE, '编辑销售线索', LEAD_FIELDS['properties'],
        path='pk', target=('crm', 'Lead', 'pk'), form_class=LeadForm,
    ),
    'crm.lead.convert': _post(
        'customer:crm_lead_convert', CRM_CHANGE, '转化销售线索', path='pk',
        target=('crm', 'Lead', 'pk'),
    ),
    'crm.opportunity.list': _read(
        'customer:crm_opportunity_list_data', CRM_VIEW, '查询商机', OPPORTUNITY_QUERY,
    ),
    'crm.opportunity.stage_move': _post(
        'customer:crm_opportunity_stage_move', CRM_CHANGE, '推进商机阶段', STAGE_FIELDS,
        ('stage_id', 'version'), path='pk', target=('crm', 'Opportunity', 'pk'),
    ),
    'crm.campaign.create': _post(
        'customer:crm_campaign_create', CRM_CREATE, '新增营销活动',
        {
            'name': {'type': 'string', 'minLength': 1, 'maxLength': 255},
            'channel': {'type': 'string', 'maxLength': 50},
            'content_template': TEXT,
            'objective': TEXT,
            'status': {'type': 'string', 'enum': ['draft', 'scheduled', 'running', 'paused', 'completed']},
            'audience_filter': {'type': 'object'},
        }, ('name', 'channel', 'content_template'), target_model='crm.MarketingCampaign',
        result_id='data.id',
    ),
    'crm.activity.create': _post(
        'customer:crm_activity_create', ACTIVITY_CREATE, '记录销售活动', ACTIVITY_FIELDS,
        ('opportunity_id', 'activity_type', 'subject'), target_model='crm.SalesActivity',
        result_id='data.id',
    ),
    'crm.task.create': _post(
        'customer:crm_task_create', ACTIVITY_CREATE, '创建销售任务', TASK_FIELDS,
        ('opportunity_id', 'title'), target_model='crm.SalesTask', result_id='data.id',
    ),
    'crm.task.complete': _post(
        'customer:crm_task_complete', ACTIVITY_CHANGE, '完成销售任务',
        {'result': TEXT}, path='pk', target=('crm', 'SalesTask', 'pk'),
    ),
    'crm.quote.create': _post(
        'customer:crm_quote_create', QUOTE_CREATE, '新增报价草稿',
        {'opportunity_id': ID,
         'currency': {'type': 'string', 'pattern': '^[A-Za-z]{3}$'},
         'valid_until': {'type': ['string', 'null'], 'maxLength': 20},
         'terms': TEXT, 'notes': TEXT},
        ('opportunity_id',), form_class=QuoteForm, target_model='crm.Quote',
        result_id='data.id',
    ),
    'crm.quote.add_line': _post(
        'customer:crm_quote_add_line', QUOTE_CHANGE, '新增报价明细', QUOTE_LINE_FIELDS,
        ('product_name',), path='pk', target_model='crm.QuoteLine', result_id='data.id',
    ),
}

for _action, _label, _fields, _required in (
    ('submit', '提交报价审批', {}, ()),
    ('approve', '审批报价', {}, ()),
    ('reject', '驳回报价', {'reason': {'type': 'string', 'minLength': 1, 'maxLength': 1000}}, ('reason',)),
    ('accept', '记录客户接受报价', {}, ()),
    ('revise', '创建报价修订版本', {}, ()),
):
    OPERATIONS[f'crm.quote.{_action}'] = _post(
        f'customer:crm_quote_{_action}', QUOTE_CHANGE, _label, _fields, _required,
        path='pk', target=('crm', 'Quote', 'pk'),
    )


UNSUPPORTED_OPERATIONS = {
    'crm.lead.detail': '原生详情页返回 HTML，未提供稳定 JSON 读取契约',
    'crm.lead.duplicate_preview': '重复预览是 HTML 页面，且查询结果不是固定业务数据契约',
    'crm.lead.assign': '批量分配包含动态多目标，无法在确认前固定逐条目标版本',
    'crm.lead.invalidate': '批量作废包含动态多目标，无法在确认前固定逐条目标版本',
    'crm.campaign.list': '原生营销活动列表返回 HTML，未提供稳定 JSON 读取契约',
    'crm.campaign.build_audience': '构建营销受众会批量写入动态成员，无法在确认前固定逐条目标版本',
    'crm.campaign.queue_delivery': '投递会触发外部发送，缺少收件人集合和逐条外部副作用预览',
    'crm.customer.merge': '客户合并跨多个模型迁移关系，当前审计变更集无法覆盖全部目标',
    'crm.customer.export': '导出会返回文件流并可能包含敏感字段，不注入对话上下文',
    'crm.opportunity.detail': '原生详情页返回 HTML，未提供稳定 JSON 读取契约',
    'crm.activity_task.list': '活动任务中心返回 HTML，未提供稳定 JSON 读取契约',
    'crm.quote.list': '原生报价列表返回 HTML，未提供稳定 JSON 读取契约',
    'crm.quote.detail': '原生报价详情返回 HTML，未提供稳定 JSON 读取契约',
    'crm.quote.convert': '报价转化会同时创建合同和订单，当前审计变更集无法覆盖多个新实体',
}


__all__ = ['OPERATIONS', 'UNSUPPORTED_OPERATIONS']
