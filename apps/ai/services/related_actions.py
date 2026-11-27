"""Offer one grounded next action after a successful chat task; never execute it here."""
import json
import logging
import re

from django.db import transaction

from apps.ai.models import AIChatMessage, AIModelConfig
from apps.ai.services.mcp_runtime import project_mcp_runtime, active_user
from apps.ai.utils.ai_client import AIClient

logger = logging.getLogger(__name__)


def _candidate(user, source, primary):
    if re.search(r'(?:不必|不用|不要|无需|暂不).{0,10}(?:建议|推荐|客户|建档|录入|关联操作)', source):
        return None
    capabilities = {item['id']: item for item in project_mcp_runtime.capabilities(user)
                    if item['intent_mode'] == 'write' and item['id'] != primary
                    and not item.get('external') and any(op in {'create', 'update'} for op in item['operations'])}
    if not capabilities:
        return None
    # Explicitly named new customer: keep the original contact details local.
    match = re.search(r'新客户[：:\s]*([^，,。；;：:\s]{2,80}?(?:公司|集团|事务所|中心))(?=[的，,。；;\s]|$)', source)
    if match and 'write.customer.create' in capabilities:
        changes = {'name': match[1]}
        tail = source[match.end():]
        person = re.match(r'的([^，,。；;\s]{1,12})[，,。；;\s]', tail)
        phone = re.match(r'的[^，,。；;\s]{1,12}[，,\s]*(?:联系电话|手机号|电话)[：:\s]*(1[3-9]\d{9})(?!\d)', tail)
        if person and phone:
            changes.update(contact_person=person[1], phone=phone[1])
        item = capabilities['write.customer.create']
        reason = f'你提到了新客户「{match[1]}」。'
    else:
        from apps.ai.services.mcp_assistant import MCPAssistant
        config = AIModelConfig.get_latest_chat_runtime_config()
        if not config:
            return None
        safe = MCPAssistant._model_payload(source[:3000])
        schema = {'type': 'object', 'properties': {
            'capability': {'type': 'string', 'enum': list(capabilities)},
            'evidence': {'type': 'string'}, 'changes': {'type': 'object'},
            'object_ids': {'type': 'array', 'items': {'type': 'integer'}}},
            'required': ['capability', 'evidence', 'changes'], 'additionalProperties': False}
        reply = AIClient.from_config(config).tool_completion([{'role': 'system', 'content':
            '主任务已完成。仅在原文中有明确、尚未办理的后续业务事项时，选一个已授权能力征询意见。'
            '无关、重复、已完成、否定、闲聊、纯查询均直接回复无。evidence 必须是原文中支持建议的连续文字。'
            '仅预填有依据的字段，不猜ID；修改必须有用户明确给出的目标ID。不能执行任何操作。'},
            {'role': 'user', 'content': json.dumps({'原文': safe, '已办能力': primary}, ensure_ascii=False)}],
            [{'type': 'function', 'function': {'name': 'offer', 'description': '提议一项后续业务', 'parameters': schema}}])
        calls = reply.get('tool_calls') or []
        if len(calls) != 1 or calls[0]['function']['name'] != 'offer':
            return None
        args = MCPAssistant._decode_tool_arguments(calls[0]['function']['arguments'])
        from apps.ai.services.mcp_runtime import validate_input
        validate_input(args, schema)
        quote = args['evidence'].strip()
        if len(quote) < 2 or quote not in safe:
            return None
        item, changes = capabilities[args['capability']], args['changes']
        allowed = item['input_schema']['properties']['changes']
        validate_input(changes, {**allowed, 'required': []})
        if any('[手机号已隐藏]' in str(value) or '[邮箱已隐藏]' in str(value) for value in changes.values()):
            return None
        reason = f'你提到「{quote}」。'
    op = item['operations'][0]
    target = {'resource': item['resource'], 'operation': op, 'changes': changes}
    if op == 'update':
        ids = args.get('object_ids', [])
        if len(ids) != 1 or not re.search(r'(?:编号|ID|#)\s*[:：]?\s*' + str(ids[0]) + r'(?!\d)', source, re.I):
            return None
        target['object_ids'] = ids
    label = ('新增' if op == 'create' else '修改') + item['label']
    if op == 'update':
        label += f"（ID: {target['object_ids'][0]}）"
    if already_registered(target):
        return None
    return target, reason + f'是否为你准备{label}？'


def already_registered(target):
    if target.get('resource') == 'customer' and target.get('operation') == 'create':
        from apps.customer.models import Customer
        name = target['changes'].get('name')
        return bool(name and Customer.objects.filter(name__iexact=name).exists())
    return False


def after_confirmation(user, result):
    parent_id = result.pop('related_parent_id', None)
    if not result.get('success') or not parent_id:
        return None
    message = AIChatMessage.objects.filter(pk=parent_id, chat__user=user).first()
    if message:
        state = message.runtime_payload or {}
        return offer_after_success(user, message, state.get('related_source'),
                                   f"write.{state.get('data_type')}.{state.get('action')}")


def offer_after_success(user, parent, source, primary):
    """Failures here must never change the outcome of the completed main task."""
    if not active_user(user) or not isinstance(parent, AIChatMessage) or not source:
        return None
    try:
        candidate = _candidate(user, source.split('用户请求: ')[-1], primary)
        if not candidate:
            return None
        target, question = candidate
        with transaction.atomic():
            parent = AIChatMessage.objects.select_for_update().get(pk=parent.pk, chat__user=user)
            state = parent.runtime_payload or {}
            if state.get('related_message_id'):
                return None
            from apps.ai.services.chat_input import _input_payload
            form = _input_payload(user, 'related_consent', target, '', '关联操作', {
                'accept': {'type': 'boolean', 'enum': [True, False], 'enumNames': ['同意，准备预览', '跳过'],
                           'description': '是否办理', 'required': True}}, {}, '同意后先核对业务预览。')
            form['task']['submit_label'] = '提交选择'
            msg = AIChatMessage.objects.create(chat_id=parent.chat_id, role='assistant', content=question)
            form['task']['input_message_id'] = msg.pk
            msg.runtime_payload = form
            msg.save(update_fields=['runtime_payload'])
            parent.runtime_payload = {**state, 'related_message_id': msg.pk}
            parent.save(update_fields=['runtime_payload'])
            return {'content': question, 'task': form['task'], 'chat_id': msg.chat_id}
    except Exception:
        logger.warning('Could not prepare optional related action for message %s', parent.pk, exc_info=True)
        return None
