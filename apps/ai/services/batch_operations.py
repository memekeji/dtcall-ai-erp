"""Selectable batches reuse the existing per-record preview and confirmation path."""

from django.db import transaction
from django.utils import timezone

MAX_BATCH_SIZE = 100


@transaction.atomic
def prepare_batch(runtime, user, requests, precomputed_results=None):
    if not requests or len(requests) > MAX_BATCH_SIZE:
        return {'success': False, 'message': '每次批量预览必须包含 1 至 100 条记录，请缩小范围。'}
    if precomputed_results is not None and len(precomputed_results) != len(requests):
        return {'success': False, 'message': '复合任务预览数量不一致，请重新发起操作。'}
    plans, rows, seen = [], [], set()
    for index, request in enumerate(requests, 1):
        name, arguments = request['tool'], request['arguments']
        if name == 'native_operation':
            from apps.ai.services.native_mcp import native_mcp_registry
            schema = native_mcp_registry.schema(user, arguments['operation_name'])
            if not schema.get('write') or schema.get('external'):
                return {'success': False, 'message': '批量预览仅支持数据库写入，不包含查询或外部服务操作。'}
        elif name not in {'business_prepare', 'custom_fields_prepare'}:
            return {'success': False, 'message': '批量操作类型无效'}
        result = (precomputed_results[index - 1]
                  if precomputed_results is not None
                  else runtime.call_tool(user, name, arguments))
        if not result.get('success') or not result.get('requires_confirmation') or not result.get('action_plan'):
            return {'success': False, 'message': f'第 {index} 条不能操作：{result.get("message", "缺少有效预览")}'}
        plan = result['action_plan']
        targets = [(change.get('app_label'), change.get('model_name'), str(change.get('object_pk')))
                   for change in result.get('change_set') or [] if str(change.get('object_pk')) != 'NEW']
        custom = (result.get('action_plan') or {}).get('context') or {}
        if custom.get('custom_object_id'):
            targets.append((custom.get('custom_app_label'), custom.get('custom_model'),
                            str(custom['custom_object_id'])))
        if seen.intersection(targets):
            return {'success': False, 'message': '同一目标记录不能在本次批量预览中重复出现'}
        seen.update(targets)
        key = str(index)
        changes = result.get('change_set') or []
        record_labels = []
        for change in changes:
            snapshot = change.get('before_snapshot') or change.get('after_snapshot') or {}
            label = next((str(snapshot[field]) for field in ('order_number', 'code', 'title', 'name')
                          if snapshot.get(field)), '')
            record_labels.append(f'{label} (ID: {change.get("object_pk", "NEW")})')
        task = result.get('task') or {}
        rows.append({'key': key, 'record': '、'.join(record_labels),
                     'action': task.get('title') or plan['operation'],
                     'previews': result.get('components') or []})
        plans.append({'key': key, 'plan': plan})
    message = f'已生成 {len(rows)} 条操作预览。请勾选要执行的数据，核对变更后点击确认；未勾选的数据不会修改。'
    return {'success': True, 'requires_confirmation': True, 'intent_type': 'DATA_UPDATE',
            'action': 'execute', 'data_type': 'batch', 'message': message,
            'action_plan': {'resource': 'batch', 'operation': 'execute', 'object_ids': [], 'changes': {},
                            'context': {'execution_source': 'batch_mcp', 'batch_plans': plans}},
            'confirmation': {'required': True, 'message': message},
            'task': {'type': 'business_handoff', 'execution_mode': 'batch_mcp_preview',
                     'title': '批量操作', 'module': '业务操作', 'data_type': 'batch', 'action': 'execute',
                     'resource_label': '候选数据', 'action_label': '选择确认',
                     'enabled': True, 'batch_items': rows,
                     'safety_notice': '确认有效期 10 分钟。执行时重新检查所选记录的权限和版本；任一失败整批撤销。'}}


def prepare_business_batch(runtime, user, arguments):
    ids = arguments.get('object_ids')
    resource, operation = arguments['resource'], arguments['operation']
    if ids is not None and 'filters' in arguments:
        return {'success': False, 'message': '请使用目标 ID 或筛选条件之一，不可混用'}
    if ids is None:
        if 'filters' not in arguments:
            return {'success': False, 'message': '请提供具体目标 ID 或明确的筛选条件'}
        filters = arguments['filters']
        if 'page' in filters or 'page_size' in filters:
            return {'success': False, 'message': '批量候选数据不接受分页参数，请缩小筛选范围'}
        result = runtime.call_tool(user, 'business_query', {
            'resource': resource, 'operation': 'list', 'filters': {**filters, 'page': 1, 'page_size': MAX_BATCH_SIZE}})
        if not result.get('success'):
            return result
        data = result.get('data') or {}
        items = data.get('items') if isinstance(data, dict) else None
        total = data.get('total') if isinstance(data, dict) else None
        if not isinstance(items, list) or type(total) is not int or total != len(items) or total > MAX_BATCH_SIZE:
            return {'success': False, 'message': '候选数据未完整返回或超过 100 条，请缩小筛选范围后重新预览。'}
        ids = [item.get('id') for item in items]
    if not ids or len(set(map(str, ids))) != len(ids):
        return {'success': False, 'message': '没有匹配记录，或目标 ID 重复，请重新查询'}
    return prepare_batch(runtime, user, [
        {'tool': 'business_prepare', 'arguments': {
            'resource': resource, 'operation': operation, 'object_ids': [pk],
            'changes': arguments.get('changes') or {}}} for pk in ids])


def confirm_batch(service, operation, confirmation, user, selected_keys):
    plans = (operation.preview_payload.get('context') or {}).get('batch_plans') or []
    by_key = {item['key']: item['plan'] for item in plans}
    if (not isinstance(selected_keys, list) or not selected_keys or len(selected_keys) > MAX_BATCH_SIZE
            or any(type(key) is not str for key in selected_keys)
            or len(set(selected_keys)) != len(selected_keys) or not set(selected_keys) <= set(by_key)):
        return {'success': False, 'message': '请在预览列表中勾选有效数据后点击确认；不支持文字确认或未展示的目标。'}
    try:
        # Child confirmations retain module, data permission, expiry and version checks.
        with transaction.atomic():
            from apps.ai.services.mcp_runtime import locked_record_version
            versions = [version for key in selected_keys
                        for version in (by_key[key].get('context') or {}).get('record_versions') or []]
            for record in sorted(versions, key=lambda row: (row['app_label'], row['model_name'], str(row['object_pk']))):
                if locked_record_version(record) != record['version']:
                    raise ValueError('所选记录已变化，请重新生成预览。本批次未写入任何数据。')
            children = []
            for key in selected_keys:
                child = service.create_preview_operation(user, operation.chat, None, None, {
                    'action_plan': by_key[key], 'confirmation': {'required': True}})
                result = service.confirm_operation(child.pk, child.confirmation_token, user)
                if not result.get('success'):
                    raise ValueError(f'第 {key} 条未执行：{result.get("message", "校验失败")}。本批次未写入任何数据。')
                children.append({'key': key, 'operation_id': child.pk})
            confirmation.is_used = True
            confirmation.confirmed_by = user
            confirmation.confirmed_at = timezone.now()
            confirmation.save(update_fields=['is_used', 'confirmed_by', 'confirmed_at'])
            operation.status = 'executed'
            operation.executed_at = timezone.now()
            operation.confirmed_payload = {**operation.preview_payload, 'selected_keys': selected_keys}
            operation.result_summary = {'selected_keys': selected_keys, 'items': children, 'count': len(children)}
            operation.save(update_fields=['status', 'executed_at', 'confirmed_payload', 'result_summary', 'updated_at'])
    except Exception as exc:
        if not isinstance(exc, ValueError):
            import logging
            logging.getLogger(__name__).exception('Batch operation %s failed', operation.pk)
        message = str(exc) if isinstance(exc, ValueError) else '批量执行失败，本批次数据库变更已撤销，请重新预览。'
        return {'success': False, 'message': message}
    return {'success': True, 'message': f'已完成所选 {len(selected_keys)} 条操作，未选记录保持不变。',
            'operation_id': operation.pk, 'selected_keys': selected_keys, 'count': len(selected_keys),
            'can_rollback': False}
