"""Guarded, explainable CRM intelligence without arbitrary query execution."""
import json
import re
from decimal import Decimal

from apps.crm.models import Opportunity

from .permissions import customer_scope, opportunity_scope
from .services import opportunity_risk_signals


class IntelligenceQueryError(ValueError):
    pass


_FORBIDDEN_QUERY = re.compile(r'\b(select|insert|update|delete|drop|alter|truncate|union|exec)\b|;', re.I)
_AMOUNT_PATTERN = re.compile(r'金额\s*(?:大于|超过|>)\s*([0-9]+(?:\.[0-9]+)?)')
_FILTER_WHITELIST = {
    'opportunity': {'amount_gte', 'stage_type', 'forecast_category'},
    'customer': {'name_contains'},
}


def _rule_explanation(opportunity):
    risks = opportunity_risk_signals(opportunity)
    facts = [
        {'field': 'amount', 'value': str(opportunity.amount), 'observed_at': opportunity.updated_at.isoformat()},
        {'field': 'stage', 'value': opportunity.stage.name, 'observed_at': opportunity.updated_at.isoformat()},
        {'field': 'probability', 'value': str(opportunity.probability), 'observed_at': opportunity.updated_at.isoformat()},
    ]
    inferences = [
        {
            'statement': risk['message'],
            'confidence': 'rule',
            'evidence': [{'code': risk['code'], **risk.get('evidence', {})}],
        }
        for risk in risks
    ]
    unknowns = []
    actions = []
    if not opportunity.primary_contact_id:
        unknowns.append('主要联系人和决策角色尚未确认')
        actions.append({'action': 'identify_decision_maker', 'reason': '商机缺少主要联系人'})
    if not opportunity.decision_criteria:
        unknowns.append('客户决策标准尚未记录')
        actions.append({'action': 'capture_decision_criteria', 'reason': '缺少可验证的决策标准'})
    if not actions:
        actions.append({'action': 'schedule_follow_up', 'reason': '维持商机推进节奏'})
    return {
        'source': 'rule_fallback',
        'model_version': 'crm-intelligence-rule-v1',
        'facts': facts,
        'inferences': inferences,
        'unknowns': unknowns,
        'next_best_actions': actions,
    }


def explain_opportunity(opportunity, *, model_output=None):
    fallback = _rule_explanation(opportunity)
    if model_output is None:
        return fallback
    try:
        candidate = json.loads(model_output) if isinstance(model_output, str) else model_output
    except (TypeError, json.JSONDecodeError):
        return fallback
    if not isinstance(candidate, dict):
        return fallback
    required = {'facts', 'inferences', 'unknowns', 'next_best_actions'}
    if not required.issubset(candidate) or any(not isinstance(candidate[key], list) for key in required):
        return fallback
    if any(not item.get('evidence') for item in candidate['inferences'] if isinstance(item, dict)):
        return fallback
    candidate = dict(candidate)
    candidate['source'] = 'validated_model'
    return candidate


def compile_query_plan(text, *, limit=50):
    text = str(text or '').strip()
    if not text:
        raise IntelligenceQueryError('查询内容不能为空')
    if _FORBIDDEN_QUERY.search(text):
        raise IntelligenceQueryError('仅支持受限 CRM 语义查询，不接受 SQL')
    resource = 'opportunity' if '商机' in text else 'customer' if '客户' in text else None
    if resource is None:
        raise IntelligenceQueryError('仅支持客户或商机查询')
    filters = {}
    if resource == 'opportunity':
        amount_match = _AMOUNT_PATTERN.search(text)
        if amount_match:
            filters['amount_gte'] = amount_match.group(1)
        if '赢单' in text:
            filters['stage_type'] = 'won'
        elif '输单' in text:
            filters['stage_type'] = 'lost'
    elif '叫' in text:
        filters['name_contains'] = text.split('叫', 1)[1].strip()[:100]
    return {'resource': resource, 'filters': filters, 'limit': min(max(int(limit), 1), 100)}


def execute_query_plan(user, plan):
    if not isinstance(plan, dict) or plan.get('resource') not in _FILTER_WHITELIST:
        raise IntelligenceQueryError('查询计划资源无效')
    resource = plan['resource']
    filters = plan.get('filters') or {}
    if not isinstance(filters, dict) or set(filters) - _FILTER_WHITELIST[resource]:
        raise IntelligenceQueryError('查询计划包含未授权字段')
    try:
        limit = min(max(int(plan.get('limit', 50)), 1), 100)
    except (TypeError, ValueError) as exc:
        raise IntelligenceQueryError('查询行数上限无效') from exc
    if resource == 'opportunity':
        queryset = opportunity_scope(user).select_related('customer', 'stage').order_by('-updated_at')
        if filters.get('amount_gte') is not None:
            try:
                queryset = queryset.filter(amount__gte=Decimal(str(filters['amount_gte'])))
            except Exception as exc:
                raise IntelligenceQueryError('金额筛选值无效') from exc
        if filters.get('stage_type'):
            if filters['stage_type'] not in {'open', 'won', 'lost'}:
                raise IntelligenceQueryError('商机阶段类型无效')
            queryset = queryset.filter(stage__stage_type=filters['stage_type'])
        rows = [
            {
                'id': item.id, 'name': item.name, 'customer_name': item.customer.name,
                'stage': item.stage.name, 'amount': str(item.amount), 'probability': str(item.probability),
            }
            for item in queryset[:limit]
        ]
    else:
        queryset = customer_scope(user).order_by('-update_time')
        if filters.get('name_contains'):
            queryset = queryset.filter(name__icontains=str(filters['name_contains'])[:100])
        rows = [{'id': item.id, 'name': item.name} for item in queryset[:limit]]
    return {'resource': resource, 'count': len(rows), 'rows': rows, 'limit': limit}
