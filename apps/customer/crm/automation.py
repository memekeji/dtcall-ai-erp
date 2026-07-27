import re
from copy import deepcopy
from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from urllib.parse import urlsplit

from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime
from django.utils.html import strip_tags

from apps.crm.models import (
    AutomationExecution,
    AutomationRule,
    CRMEvent,
    CRMImmutableError,
    Lead,
    Opportunity,
    SalesTask,
)
from apps.customer.models import Customer

from .events import claim_pending_events, preview_pending_events, publish_event


MAX_AUTOMATION_DEPTH = 5
MAX_EVENT_ATTEMPTS = 5
MAX_CONDITION_DEPTH = 10
MAX_CONDITION_ITEMS = 100
MAX_ACTIONS = 100
_SAFE_PATH = re.compile(r'^[a-z][a-z0-9]*(?:\.[a-z][a-z0-9_]*)*$')
_ROOTS = frozenset({'event', 'payload', 'opportunity', 'customer', 'lead'})
_OPERATORS = frozenset({
    'eq', 'ne', 'gt', 'gte', 'lt', 'lte', 'in', 'not_in', 'contains',
    'not_contains', 'starts_with', 'ends_with', 'is_empty', 'is_not_empty',
})
_ACTION_TYPES = frozenset({'create_task', 'update_field', 'assign', 'notify', 'emit_event'})
_EVENT_TYPE = re.compile(r'^[a-z][a-z0-9_.-]{0,99}$')
_SAFE_ACTION_URL = re.compile(r'^/[A-Za-z0-9/_?&=.%:+#~,-]*$')
_OPPORTUNITY_FIELDS = frozenset({
    'description', 'decision_criteria', 'procurement_process', 'risk_summary',
    'expected_close_date',
})
_LEAD_FIELDS = frozenset({
    'source_detail', 'industry', 'company_size', 'product_interest',
    'next_follow_at',
})
_CUSTOMER_FIELDS = frozenset({
    'ai_next_followup_suggestion', 'ai_score', 'intent_status',
})


class AutomationConfigurationError(RuntimeError):
    """Rule JSON is invalid or requests behavior outside the allowlist."""


@dataclass
class ProcessingResult:
    claimed: int = 0
    completed: int = 0
    failed: int = 0
    dead: int = 0
    previewed: int = 0

    def as_dict(self):
        return asdict(self)


class MessageNotificationAdapter:
    def send(self, **message):
        from apps.message.services import MessageService

        notification = MessageService.send_notification(
            title=message['title'],
            content=message.get('content', ''),
            category_code=message.get('category_code', 'task'),
            user_ids=message.get('user_ids'),
            department_ids=message.get('department_ids'),
            priority=message.get('priority', 2),
            related_object_type=message.get('related_object_type', ''),
            related_object_id=message.get('related_object_id'),
            action_url=message.get('action_url', ''),
        )
        return {'message_id': notification.id if notification else None}


def _json_value(value):
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    return value


def _model_snapshot(instance, fields):
    return {field: _json_value(getattr(instance, field)) for field in fields}


def build_event_snapshot(event):
    snapshot = {
        'event': {
            'id': event.id,
            'event_type': event.event_type,
            'aggregate_type': event.aggregate_type,
            'aggregate_id': event.aggregate_id,
            'created_at': _json_value(event.created_at),
        },
        'payload': deepcopy(event.payload or {}),
    }
    if event.aggregate_type == 'crm.opportunity':
        opportunity = Opportunity.objects.select_related('stage', 'pipeline').filter(
            pk=event.aggregate_id, deleted_at__isnull=True
        ).first()
        if opportunity:
            snapshot['opportunity'] = _model_snapshot(opportunity, (
                'id', 'name', 'owner_id', 'department_id', 'customer_id', 'stage_id',
                'amount', 'currency', 'probability', 'forecast_category',
                'expected_close_date', 'description', 'decision_criteria',
                'procurement_process', 'risk_summary', 'version',
            ))
            snapshot['opportunity']['stage_code'] = opportunity.stage.code
            snapshot['opportunity']['pipeline_code'] = opportunity.pipeline.code
    elif event.aggregate_type == 'crm.lead':
        lead = Lead.objects.filter(pk=event.aggregate_id, deleted_at__isnull=True).first()
        if lead:
            snapshot['lead'] = _model_snapshot(lead, (
                'id', 'company_name', 'contact_name', 'source', 'industry', 'status',
                'score', 'owner_id', 'department_id', 'next_follow_at',
            ))
    elif event.aggregate_type == 'customer.customer':
        customer = Customer.objects.filter(pk=event.aggregate_id, delete_time=0).first()
        if customer:
            snapshot['customer'] = _model_snapshot(customer, (
                'id', 'name', 'belong_uid', 'industry_id', 'intent_status', 'ai_score',
            ))
    return snapshot


def _resolve_path(snapshot, path):
    if not isinstance(path, str) or not _SAFE_PATH.fullmatch(path):
        raise AutomationConfigurationError('条件字段路径不合法')
    parts = path.split('.')
    if parts[0] not in _ROOTS:
        raise AutomationConfigurationError('条件字段根对象不受支持')
    value = snapshot
    for part in parts:
        if not isinstance(value, dict):
            return None
        value = value.get(part)
    return value


def _validated_literal(value):
    if isinstance(value, dict):
        raise AutomationConfigurationError('条件值只能是标量或标量列表')
    if isinstance(value, (list, tuple)):
        if any(isinstance(item, (dict, list, tuple)) for item in value):
            raise AutomationConfigurationError('条件列表不能包含可执行或嵌套对象')
        return list(value)
    return value


def _decimal_pair(left, right):
    if isinstance(left, bool) or isinstance(right, bool):
        return None
    try:
        return Decimal(str(left)), Decimal(str(right))
    except (InvalidOperation, TypeError, ValueError):
        return None


def _compare(left, operator, right):
    if operator not in _OPERATORS:
        raise AutomationConfigurationError('条件比较运算符不受支持')
    right = _validated_literal(right)
    if operator == 'is_empty':
        return left in (None, '', [], (), {})
    if operator == 'is_not_empty':
        return left not in (None, '', [], (), {})
    if operator in {'gt', 'gte', 'lt', 'lte'}:
        pair = _decimal_pair(left, right)
        if pair is not None:
            left, right = pair
        if left is None:
            return False
        try:
            return {
                'gt': left > right,
                'gte': left >= right,
                'lt': left < right,
                'lte': left <= right,
            }[operator]
        except TypeError:
            return False
    if operator == 'eq':
        pair = _decimal_pair(left, right)
        return pair[0] == pair[1] if pair is not None else left == right
    if operator == 'ne':
        return not _compare(left, 'eq', right)
    if operator == 'in':
        return isinstance(right, list) and left in right
    if operator == 'not_in':
        return isinstance(right, list) and left not in right
    if operator in {'contains', 'not_contains'}:
        try:
            contains = right in left
        except (TypeError, ValueError):
            contains = False
        return contains if operator == 'contains' else not contains
    if operator == 'starts_with':
        return isinstance(left, str) and isinstance(right, str) and left.startswith(right)
    if operator == 'ends_with':
        return isinstance(left, str) and isinstance(right, str) and left.endswith(right)
    raise AutomationConfigurationError('条件比较运算符不受支持')


def evaluate_conditions(conditions, snapshot, *, _depth=0):
    if _depth > MAX_CONDITION_DEPTH:
        raise AutomationConfigurationError('条件嵌套层级超过安全上限')
    if conditions in ({}, None):
        return True
    if not isinstance(conditions, dict):
        raise AutomationConfigurationError('条件必须是结构化对象')
    group_keys = [key for key in ('all', 'any', 'not') if key in conditions]
    if group_keys:
        if len(group_keys) != 1 or len(conditions) != 1:
            raise AutomationConfigurationError('条件组每层只能使用一个逻辑运算符')
        key = group_keys[0]
        children = conditions[key]
        if key == 'not':
            return not evaluate_conditions(children, snapshot, _depth=_depth + 1)
        if not isinstance(children, list) or not children:
            raise AutomationConfigurationError('条件组必须包含非空条件列表')
        if len(children) > MAX_CONDITION_ITEMS:
            raise AutomationConfigurationError('条件组项目数超过安全上限')
        results = [
            evaluate_conditions(child, snapshot, _depth=_depth + 1)
            for child in children
        ]
        return all(results) if key == 'all' else any(results)
    if set(conditions) != {'field', 'operator', 'value'}:
        raise AutomationConfigurationError('单项条件必须包含字段、运算符和值')
    return _compare(
        _resolve_path(snapshot, conditions['field']),
        conditions['operator'],
        conditions['value'],
    )


def _action_items(rule):
    actions = rule.actions
    if not isinstance(actions, dict) or set(actions) != {'items'}:
        raise AutomationConfigurationError('规则动作必须使用items列表')
    items = actions['items']
    if not isinstance(items, list) or not items:
        raise AutomationConfigurationError('规则至少需要一个动作')
    if len(items) > MAX_ACTIONS:
        raise AutomationConfigurationError('规则动作数超过安全上限')
    for action in items:
        if not isinstance(action, dict) or action.get('type') not in _ACTION_TYPES:
            raise AutomationConfigurationError('不支持的自动化动作')
        delay_seconds = _configuration_int(
            action.get('delay_seconds', 0), '动作延迟', minimum=0
        )
        if delay_seconds < 0:
            raise AutomationConfigurationError('动作延迟不能为负数')
        action_type = action['type']
        if action_type == 'create_task':
            if not str(action.get('title', '')).strip():
                raise AutomationConfigurationError('任务标题不能为空')
            if action.get('owner_id') is not None:
                _configuration_int(action['owner_id'], '任务负责人ID', minimum=1)
            _configuration_int(action.get('due_in_minutes', 0), '任务截止分钟', minimum=0)
            if action.get('priority', 'normal') not in dict(SalesTask.PRIORITY_CHOICES):
                raise AutomationConfigurationError('任务优先级不受支持')
        elif action_type == 'update_field':
            allowed_fields = _OPPORTUNITY_FIELDS | _LEAD_FIELDS | _CUSTOMER_FIELDS
            if action.get('field') not in allowed_fields:
                raise AutomationConfigurationError('字段不允许自动更新')
            _validated_literal(action.get('value'))
        elif action_type == 'assign':
            _configuration_int(action.get('owner_id'), '动作负责人ID', minimum=1)
        elif action_type == 'notify':
            title = str(action.get('title', '')).strip()
            if not title:
                raise AutomationConfigurationError('通知标题不能为空')
            if strip_tags(title) != title or any(ord(char) < 32 for char in title):
                raise AutomationConfigurationError('通知标题只能使用安全纯文本')
            user_ids = _configuration_id_list(action.get('user_ids'), '通知用户')
            department_ids = _configuration_id_list(
                action.get('department_ids'), '通知部门'
            )
            if not user_ids and not department_ids:
                raise AutomationConfigurationError('通知必须配置接收用户或部门')
            _configuration_int(action.get('priority', 2), '通知优先级', minimum=1)
            _validate_action_url(action.get('action_url', ''))
        elif action_type == 'emit_event':
            event_type = str(action.get('event_type', '')).strip()
            if not _EVENT_TYPE.fullmatch(event_type):
                raise AutomationConfigurationError('派生事件类型不合法')
            if not isinstance(action.get('payload', {}), dict):
                raise AutomationConfigurationError('派生事件载荷必须是结构化对象')
    return items


def _configuration_int(value, label, *, minimum=None):
    if isinstance(value, bool):
        raise AutomationConfigurationError(f'{label}必须是整数')
    try:
        parsed = int(value)
    except (TypeError, ValueError) as exc:
        raise AutomationConfigurationError(f'{label}必须是整数') from exc
    if minimum is not None and parsed < minimum:
        raise AutomationConfigurationError(f'{label}不能小于{minimum}')
    return parsed


def _configuration_id_list(value, label):
    if value is None:
        return []
    if not isinstance(value, list):
        raise AutomationConfigurationError(f'{label}必须使用ID列表')
    return [_configuration_int(item, label, minimum=1) for item in value]


def _validate_action_url(value):
    action_url = str(value or '')
    if not action_url:
        return ''
    parsed = urlsplit(action_url)
    if (
        not action_url.startswith('/')
        or action_url.startswith('//')
        or parsed.scheme
        or parsed.netloc
        or not _SAFE_ACTION_URL.fullmatch(action_url)
        or '\\' in action_url
        or any(ord(char) < 32 for char in action_url)
    ):
        raise AutomationConfigurationError('通知跳转地址只能使用安全站内路径')
    return action_url


def validate_rule_configuration(rule):
    if not _EVENT_TYPE.fullmatch(str(rule.trigger_type or '').strip()):
        raise AutomationConfigurationError('规则触发事件类型不合法')
    validation_snapshot = {root: {} for root in _ROOTS}
    evaluate_conditions(rule.conditions, validation_snapshot)
    _action_items(rule)


def create_rule_version(rule_id, *, created_by=None):
    with transaction.atomic():
        source_code = AutomationRule.objects.values_list('code', flat=True).get(
            pk=rule_id
        )
        versions = list(AutomationRule.objects.select_for_update().filter(
            code=source_code
        ).order_by('id'))
        source = next((rule for rule in versions if rule.id == rule_id), None)
        if source is None:
            raise AutomationRule.DoesNotExist('源规则版本不存在')
        latest = max(rule.version for rule in versions)
        return AutomationRule.objects.create(
            code=source.code,
            name=source.name,
            trigger_type=source.trigger_type,
            status='draft',
            version=latest + 1,
            conditions=deepcopy(source.conditions),
            actions=deepcopy(source.actions),
            created_by=created_by or source.created_by,
        )


def publish_rule(rule_id):
    with transaction.atomic():
        rule_code = AutomationRule.objects.values_list('code', flat=True).get(
            pk=rule_id
        )
        versions = list(AutomationRule.objects.select_for_update().filter(
            code=rule_code
        ).order_by('id'))
        rule = next((item for item in versions if item.id == rule_id), None)
        if rule is None:
            raise AutomationRule.DoesNotExist('待发布规则版本不存在')
        if rule.status == 'active':
            return rule
        if rule.status != 'draft':
            raise CRMImmutableError('只有草稿规则可以发布')
        validate_rule_configuration(rule)
        previous = [
            item for item in versions
            if item.id != rule.id and item.status == 'active'
        ]
        for published in previous:
            published.status = 'inactive'
            published.save(
                update_fields=['status', 'updated_at'], _allow_status_transition=True
            )
        rule.status = 'active'
        rule.save(
            update_fields=['status', 'updated_at'], _allow_status_transition=True
        )
        return rule


def _event_depth(event):
    metadata = (event.payload or {}).get('_meta') or {}
    try:
        return max(0, int(metadata.get('automation_depth', 0)))
    except (TypeError, ValueError):
        raise AutomationConfigurationError('自动化深度必须是整数')


def _load_context(event):
    if event.aggregate_type == 'crm.opportunity':
        opportunity = Opportunity.objects.select_for_update().filter(
            pk=event.aggregate_id, deleted_at__isnull=True
        ).first()
        return {'opportunity': opportunity, 'customer': opportunity.customer if opportunity else None}
    if event.aggregate_type == 'crm.lead':
        return {'lead': Lead.objects.select_for_update().filter(
            pk=event.aggregate_id, deleted_at__isnull=True
        ).first()}
    if event.aggregate_type == 'customer.customer':
        return {'customer': Customer.objects.select_for_update().filter(
            pk=event.aggregate_id, delete_time=0
        ).first()}
    return {}


def _active_user(user_id):
    user_model = get_user_model()
    user = user_model._default_manager.select_for_update().filter(pk=user_id).first()
    if user is None or (hasattr(user, 'status') and user.status != 1):
        raise AutomationConfigurationError('动作负责人不存在或不可用')
    if hasattr(user, 'is_active') and not user.is_active:
        raise AutomationConfigurationError('动作负责人不存在或不可用')
    return user


def _parse_field_value(field, value):
    if field == 'expected_close_date' and isinstance(value, str):
        parsed = parse_date(value)
        if parsed is None:
            raise AutomationConfigurationError('预计成交日期格式不正确')
        return parsed
    if field == 'next_follow_at' and isinstance(value, str):
        parsed = parse_datetime(value)
        if parsed is None:
            raise AutomationConfigurationError('下次跟进时间格式不正确')
        return parsed
    return value


def _execute_update_field(action, context):
    field = action.get('field')
    value = _parse_field_value(field, action.get('value'))
    if context.get('opportunity') is not None:
        if field not in _OPPORTUNITY_FIELDS:
            raise AutomationConfigurationError('商机字段不允许自动更新')
        opportunity = context['opportunity']
        opportunity.optimistic_update(opportunity.version, **{field: value})
        return {'object': 'opportunity', 'field': field}
    if context.get('lead') is not None:
        if field not in _LEAD_FIELDS:
            raise AutomationConfigurationError('线索字段不允许自动更新')
        lead = context['lead']
        setattr(lead, field, value)
        lead.save(update_fields=[field, 'updated_at'])
        return {'object': 'lead', 'field': field}
    if context.get('customer') is not None:
        if field not in _CUSTOMER_FIELDS:
            raise AutomationConfigurationError('客户字段不允许自动更新')
        customer = context['customer']
        setattr(customer, field, value)
        customer.save(update_fields=[field])
        return {'object': 'customer', 'field': field}
    raise AutomationConfigurationError('事件对象不存在，无法更新字段')


def _execute_assignment(action, context):
    owner = _active_user(action.get('owner_id'))
    if context.get('opportunity') is not None:
        opportunity = context['opportunity']
        opportunity.optimistic_update(opportunity.version, owner=owner)
        return {'object': 'opportunity', 'owner_id': owner.id}
    if context.get('lead') is not None:
        lead = context['lead']
        lead.owner = owner
        lead.save(update_fields=['owner', 'updated_at'])
        return {'object': 'lead', 'owner_id': owner.id}
    if context.get('customer') is not None:
        customer = context['customer']
        customer.belong_uid = owner.id
        customer.save(update_fields=['belong_uid'])
        return {'object': 'customer', 'owner_id': owner.id}
    raise AutomationConfigurationError('事件对象不存在，无法分配负责人')


def _execute_task(action, context, rule, now):
    title = str(action.get('title', '')).strip()
    if not title:
        raise AutomationConfigurationError('任务标题不能为空')
    owner = _active_user(action.get('owner_id')) if action.get('owner_id') else None
    due_minutes = int(action.get('due_in_minutes', 0))
    if due_minutes < 0:
        raise AutomationConfigurationError('任务截止时间不能为负数')
    priority = action.get('priority', 'normal')
    if priority not in dict(SalesTask.PRIORITY_CHOICES):
        raise AutomationConfigurationError('任务优先级不受支持')
    opportunity = context.get('opportunity')
    lead = context.get('lead')
    customer = context.get('customer') or (opportunity.customer if opportunity else None)
    if not any((opportunity, lead, customer)):
        raise AutomationConfigurationError('任务必须关联CRM业务对象')
    task = SalesTask.objects.create(
        title=title,
        description=str(action.get('description', '')),
        priority=priority,
        owner=owner or getattr(opportunity or lead, 'owner', None),
        due_at=now + timedelta(minutes=due_minutes) if due_minutes else None,
        opportunity=opportunity,
        lead=lead,
        customer=customer,
        created_by=rule.created_by,
    )
    return {'task_id': task.id}


def _generated_payload(event, action, depth):
    payload = deepcopy(action.get('payload') or {})
    if not isinstance(payload, dict):
        raise AutomationConfigurationError('派生事件载荷必须是结构化对象')
    payload['_meta'] = {
        'automation_depth': depth,
        'causation_event_id': event.id,
    }
    return payload


def _schedule_action(event, rule, action, action_index, now, depth):
    delayed_action = deepcopy(action)
    delayed_action.pop('delay_seconds', None)
    return publish_event(
        event_type='automation.action_due',
        aggregate_type=event.aggregate_type,
        aggregate_id=event.aggregate_id,
        payload={
            'source_event_id': event.id,
            'rule_id': rule.id,
            'action_index': action_index,
            'action': delayed_action,
            '_meta': {'automation_depth': depth, 'causation_event_id': event.id},
        },
        idempotency_key=f'automation:{event.id}:rule:{rule.id}:action:{action_index}:due',
        available_at=now + timedelta(seconds=int(action.get('delay_seconds', 0))),
    )


def _execute_action(action, *, event, rule, context, adapter, now, action_index):
    action_type = action['type']
    depth = _event_depth(event)
    delay_seconds = int(action.get('delay_seconds', 0))
    if action_type == 'notify' and event.event_type != 'automation.action_due':
        child = _schedule_action(event, rule, action, action_index, now, depth)
        return {'scheduled_event_id': child.id, 'delivery': 'outbox'}
    if delay_seconds:
        if depth >= MAX_AUTOMATION_DEPTH:
            return {'status': 'loop_protected'}
        child = _schedule_action(event, rule, action, action_index, now, depth + 1)
        return {'scheduled_event_id': child.id}
    if action_type == 'create_task':
        return _execute_task(action, context, rule, now)
    if action_type == 'update_field':
        return _execute_update_field(action, context)
    if action_type == 'assign':
        return _execute_assignment(action, context)
    if action_type == 'notify':
        user_ids = action.get('user_ids')
        department_ids = action.get('department_ids')
        if not isinstance(user_ids or [], list) or not isinstance(department_ids or [], list):
            raise AutomationConfigurationError('通知接收人必须使用ID列表')
        result = adapter.send(
            title=str(action.get('title', '')).strip(),
            content=str(action.get('content', '')),
            category_code=action.get('category_code', 'task'),
            user_ids=user_ids,
            department_ids=department_ids,
            priority=int(action.get('priority', 2)),
            related_object_type=event.aggregate_type,
            related_object_id=int(event.aggregate_id) if str(event.aggregate_id).isdigit() else None,
            action_url=_validate_action_url(action.get('action_url', '')),
            idempotency_key=event.idempotency_key,
        )
        return result or {}
    if action_type == 'emit_event':
        event_type = str(action.get('event_type', '')).strip()
        if not event_type:
            raise AutomationConfigurationError('派生事件类型不能为空')
        if depth >= MAX_AUTOMATION_DEPTH:
            return {'status': 'loop_protected'}
        child = publish_event(
            event_type=event_type,
            aggregate_type=event.aggregate_type,
            aggregate_id=event.aggregate_id,
            payload=_generated_payload(event, action, depth + 1),
            idempotency_key=(
                f'automation:{event.id}:rule:{rule.id}:action:{action_index}:depth:{depth + 1}'
            ),
        )
        return {'event_id': child.id}
    raise AutomationConfigurationError('不支持的自动化动作')


def _run_actions(event, rule, actions, adapter, now):
    context = _load_context(event)
    results = []
    ordered = sorted(enumerate(actions), key=lambda item: item[1]['type'] == 'notify')
    for index, action in ordered:
        results.append(_execute_action(
            action,
            event=event,
            rule=rule,
            context=context,
            adapter=adapter,
            now=now,
            action_index=index,
        ))
    return results


def _execution_for(rule, event, snapshot, now):
    execution, _ = AutomationExecution.objects.get_or_create(
        rule=rule,
        event=event,
        defaults={
            'idempotency_key': f'rule:{rule.id}:event:{event.id}',
            'input_snapshot': snapshot,
        },
    )
    if execution.status in {'completed', 'skipped'}:
        return execution, False
    execution.status = 'running'
    execution.attempts += 1
    execution.started_at = now
    execution.finished_at = None
    execution.error = ''
    execution.save(update_fields=[
        'status', 'attempts', 'started_at', 'finished_at', 'error'
    ])
    return execution, True


def _process_action_due(event, adapter, now):
    payload = event.payload or {}
    rule = AutomationRule.objects.get(pk=payload.get('rule_id'))
    action = payload.get('action')
    if not isinstance(action, dict) or action.get('type') not in _ACTION_TYPES:
        raise AutomationConfigurationError('延迟动作快照不合法')
    temporary_rule = type('ActionRule', (), {'actions': {'items': [action]}})()
    _action_items(temporary_rule)
    snapshot = build_event_snapshot(event)
    execution, should_run = _execution_for(rule, event, snapshot, now)
    if not should_run:
        return
    result = _execute_action(
        action,
        event=event,
        rule=rule,
        context=_load_context(event),
        adapter=adapter,
        now=now,
        action_index=int(payload.get('action_index', 0)),
    )
    execution.status = 'completed'
    execution.result = {'actions': [result], 'delayed': True}
    execution.finished_at = now
    execution.save(update_fields=['status', 'result', 'finished_at'])


def _complete_event(event_id, now):
    with transaction.atomic():
        event = CRMEvent.objects.select_for_update().get(pk=event_id)
        if event.status != 'processing':
            return
        event.status = 'completed'
        event.processed_at = now
        event.locked_at = None
        event.locked_by = ''
        event.last_error = ''
        event.save(update_fields=[
            'status', 'processed_at', 'locked_at', 'locked_by', 'last_error'
        ])


def _process_rule(event_id, rule_id, snapshot, adapter, now):
    with transaction.atomic():
        event = CRMEvent.objects.select_for_update().get(
            pk=event_id, status='processing'
        )
        rule = AutomationRule.objects.get(pk=rule_id)
        actions = _action_items(rule)
        execution, should_run = _execution_for(rule, event, snapshot, now)
        if not should_run:
            return
        if not evaluate_conditions(rule.conditions, snapshot):
            execution.status = 'skipped'
            execution.result = {'matched': False}
            execution.finished_at = now
            execution.save(update_fields=['status', 'result', 'finished_at'])
            return
        results = _run_actions(event, rule, actions, adapter, now)
        execution.status = 'completed'
        execution.result = {'matched': True, 'actions': results}
        execution.finished_at = now
        execution.save(update_fields=['status', 'result', 'finished_at'])


def _process_event(event_id, adapter, now):
    event = CRMEvent.objects.get(pk=event_id)
    if event.status != 'processing':
        return
    if event.event_type == 'automation.action_due':
        with transaction.atomic():
            event = CRMEvent.objects.select_for_update().get(
                pk=event_id, status='processing'
            )
            _process_action_due(event, adapter, now)
        _complete_event(event_id, now)
        return

    snapshot = build_event_snapshot(event)
    rule_ids = list(AutomationRule.objects.filter(
        status='active', trigger_type=event.event_type, deleted_at__isnull=True
    ).order_by('code', '-version', 'id').values_list('id', flat=True))
    for rule_id in rule_ids:
        try:
            _process_rule(event_id, rule_id, snapshot, adapter, now)
        except Exception as exc:
            exc.automation_rule_id = rule_id
            raise
    _complete_event(event_id, now)


def _record_failure(event_id, error, now, *, permanent, rule_id=None):
    with transaction.atomic():
        event = CRMEvent.objects.select_for_update().get(pk=event_id)
        event.status = 'dead' if permanent or event.attempts >= MAX_EVENT_ATTEMPTS else 'failed'
        event.last_error = str(error)[:4000]
        if event.status == 'failed':
            event.available_at = now + timedelta(
                seconds=min(2 ** max(event.attempts, 1), 300)
            )
        event.locked_at = None
        event.locked_by = ''
        event.save(update_fields=[
            'status', 'available_at', 'last_error', 'locked_at', 'locked_by'
        ])
        rule = AutomationRule.objects.filter(pk=rule_id).first() if rule_id else None
        if event.event_type == 'automation.action_due':
            rule = rule or AutomationRule.objects.filter(
                pk=(event.payload or {}).get('rule_id')
            ).first()
        if rule is None:
            matching_rules = list(AutomationRule.objects.filter(
                status='active', trigger_type=event.event_type, deleted_at__isnull=True
            ).order_by('code', '-version', 'id')[:2])
            rule = matching_rules[0] if len(matching_rules) == 1 else None
        if rule is not None:
            snapshot = build_event_snapshot(event)
            execution, _ = AutomationExecution.objects.get_or_create(
                rule=rule,
                event=event,
                defaults={
                    'idempotency_key': f'rule:{rule.id}:event:{event.id}',
                    'input_snapshot': snapshot,
                },
            )
            execution.status = 'failed'
            execution.attempts = max(execution.attempts + 1, event.attempts)
            execution.error = str(error)[:4000]
            execution.started_at = execution.started_at or now
            execution.finished_at = now
            execution.save(update_fields=[
                'status', 'attempts', 'error', 'started_at', 'finished_at'
            ])
    return event.status


def _preview_event(event):
    snapshot = build_event_snapshot(event)
    if event.event_type == 'automation.action_due':
        payload = event.payload or {}
        action = payload.get('action')
        if not isinstance(action, dict) or action.get('type') not in _ACTION_TYPES:
            raise AutomationConfigurationError('延迟动作快照不合法')
        return
    rules = AutomationRule.objects.filter(
        status='active', trigger_type=event.event_type, deleted_at__isnull=True
    )
    for rule in rules:
        _action_items(rule)
        evaluate_conditions(rule.conditions, snapshot)


def process_pending_events(
    *, limit=100, worker_id='crm-worker', retry_failed=False, dry_run=False,
    notification_adapter=None, now=None,
):
    now = now or timezone.now()
    adapter = notification_adapter or MessageNotificationAdapter()
    result = ProcessingResult()
    if dry_run:
        events = preview_pending_events(
            limit=limit,
            retry_failed=retry_failed,
            now=now,
            max_attempts=MAX_EVENT_ATTEMPTS,
        )
        for event in events:
            _preview_event(event)
        result.previewed = len(events)
        return result

    events = claim_pending_events(
        limit=limit,
        worker_id=worker_id,
        retry_failed=retry_failed,
        now=now,
        max_attempts=MAX_EVENT_ATTEMPTS,
    )
    result.claimed = len(events)
    for event in events:
        try:
            _process_event(event.id, adapter, now)
        except AutomationConfigurationError as exc:
            _record_failure(
                event.id,
                exc,
                now,
                permanent=True,
                rule_id=getattr(exc, 'automation_rule_id', None),
            )
            result.dead += 1
        except Exception as exc:
            status = _record_failure(
                event.id,
                exc,
                now,
                permanent=False,
                rule_id=getattr(exc, 'automation_rule_id', None),
            )
            if status == 'dead':
                result.dead += 1
            else:
                result.failed += 1
        else:
            result.completed += 1
    return result
