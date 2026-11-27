"""Session-bound MCP tools over the project's business services."""

import ast
import hashlib
import inspect
import json
import math
import re
from functools import lru_cache
from textwrap import dedent
from types import SimpleNamespace
from uuid import UUID

from django.apps import apps
from django.db import transaction
from django.core.serializers.json import DjangoJSONEncoder
from django.core.exceptions import FieldDoesNotExist, ObjectDoesNotExist, ValidationError, PermissionDenied
from django.http import Http404

from apps.ai.services.action_contracts import AIActionRequest
from apps.ai.services.action_gateway import AIActionGateway
from apps.ai.services.permission_guard import AIPermissionGuard
from apps.ai.services.project_mcp_service import project_mcp_service
from apps.ai.services.query_service import query_service

PROTOCOL_VERSION = '2025-06-18'
PERSONAL_RESOURCES = {'schedule', 'enterprise', 'work_record', 'work_report', 'personal_note', 'personal_task', 'personal_contact'}
OBJECT_ID_SCHEMA = {'anyOf': [{'type': 'integer', 'minimum': 1}, {'type': 'string', 'format': 'uuid'}]}
# These legacy adapters bypass stock/ledger side effects or expose credentials.
UNAVAILABLE_WRITES = {'ai_model_config', 'invoice', 'stockin', 'stockout', 'finance_order_record',
                      'finance_account', 'finance_bank_transaction', 'finance_receivable', 'finance_payable'}
FINANCE_OPERATIONS = {'finance_expense': {'create', 'update'}, 'finance_invoice': {'create', 'update'},
                      'finance_income': {'create'}, 'payment': {'create', 'update'}}


def active_user(user):
    return bool(getattr(user, 'is_authenticated', False)
                and getattr(user, 'is_active', True) and getattr(user, 'status', 1) == 1)


def module_enabled(resource):
    from apps.ai.services.enhanced_intent_service import EnhancedIntentService
    from apps.system.decorators.module_check import get_module_from_request

    resource = {'production': 'production_plan', 'crm': 'customer'}.get(resource, resource)
    path = EnhancedIntentService.BUSINESS_HANDOFF_CONFIG.get(resource, {}).get('list_url')
    if not path:
        permission = query_service.permission_mapping.get(resource, '')
        app = permission.split('.')[0] if permission else resource.split('_', 1)[0]
        path = '/system/' if resource.startswith(('asset', 'vehicle', 'seal', 'document_category', 'meeting_room', 'meeting_reservation')) else f'/{app}/'
    module = get_module_from_request(SimpleNamespace(path=path)) if path else None
    return module is None or module.is_active


class ProjectMCPRuntime:
    def capabilities(self, user):
        if not active_user(user):
            return []
        from apps.ai.services.native_mcp import native_mcp_registry

        gateway = AIActionGateway()
        result = native_mcp_registry.public_capabilities(user)
        for item in project_mcp_service.get_capability_catalog():
            resource = item['resource']
            if resource in {'finance', 'expense', 'income', 'production'}:
                continue
            if not module_enabled(resource):
                continue
            if item['intent_mode'] == 'query':
                if not query_service.check_permission(user, resource):
                    continue
                operations = [op for op in self.query_schema(resource)['operations'] if op in item['operations']]
                if not operations:
                    continue
            else:
                if resource in UNAVAILABLE_WRITES:
                    continue
                try:
                    adapter = gateway.get_adapter(resource)
                except KeyError:
                    continue
                operations = item['operations']
                # Existing adapters for these resources only change existing records.
                if resource in {'project', 'disk'} and 'create' in operations:
                    continue
                if resource in FINANCE_OPERATIONS and not set(operations) <= FINANCE_OPERATIONS[resource]:
                    continue
                code = item.get('permission_code')
                if code and not AIPermissionGuard()._check_exact_permission(user, code):
                    continue
                if not code and resource not in PERSONAL_RESOURCES | {'approval', 'approval_task'}:
                    continue
                item = {**item, 'execution_mode': 'mcp_preview',
                        'skill_tags': [tag for tag in item.get('skill_tags', []) if tag != 'rollback_supported'],
                        'input_schema': {'type': 'object', 'properties': {
                            'changes': self.action_schema(resource, operations[0], adapter),
                            'object_ids': {'type': 'array', 'items': OBJECT_ID_SCHEMA, 'maxItems': 1},
                        }, 'required': ['changes'] if operations[0] == 'create' else ['object_ids'],
                            'additionalProperties': False}}
            result.append({**item, 'operations': operations})
        return result

    def list_tools(self, user, compact=False):
        if not active_user(user):
            return []
        capabilities = self.capabilities(user)
        readable = sorted({item['resource'] for item in capabilities if item['intent_mode'] == 'query' and not item['resource'].startswith('native:')})
        writable = sorted({item['resource'] for item in capabilities if item['intent_mode'] == 'write' and not item['resource'].startswith('native:')})
        definitions = [
            ('customer_deal_ranking', '服务端统计成交客户订单金额、合计、排名和最大客户。沿用系统存在订单的成交口径，包含所有履约状态，不等于已收款。不要自行从分页订单计算排名。', {
                'filters': {'type': 'object', 'properties': {
                    'scope': {'type': 'string', 'enum': ['owned_by_me']},
                    'customer_name': {'type': 'string', 'maxLength': 255},
                    'time_range': {'type': 'string', 'enum': ['today', 'yesterday', 'this_week', 'last_week', 'this_month', 'last_month', 'this_year', 'last_year']},
                    'page': {'type': 'integer', 'minimum': 1},
                    'page_size': {'type': 'integer', 'minimum': 1, 'maximum': 100},
                }, 'additionalProperties': False},
            }, []),
            ('request_input', '在对话中动态收集完成当前请求所需的结构化信息。字段由模型按当前任务定义，但只支持受限类型，不执行任何业务写入；提交后继续当前对话。只收集必要字段，不要索取密码、密钥等凭据。', {
                'title': {'type': 'string', 'minLength': 1, 'maxLength': 100},
                'purpose': {'type': 'string', 'minLength': 1, 'maxLength': 500},
                'fields': {'type': 'array', 'minItems': 1, 'maxItems': 20, 'items': {
                    'type': 'object', 'properties': {
                        'key': {'type': 'string', 'pattern': '^[a-z][a-z0-9_]{0,31}$'},
                        'label': {'type': 'string', 'minLength': 1, 'maxLength': 80},
                        'type': {'type': 'string', 'enum': ['text', 'textarea', 'integer', 'number', 'date', 'time', 'datetime', 'boolean', 'select']},
                        'required': {'type': 'boolean'},
                        'options': {'type': 'array', 'maxItems': 50, 'items': {
                            'type': 'object', 'properties': {
                                'value': {'type': 'string', 'minLength': 1, 'maxLength': 100},
                                'label': {'type': 'string', 'minLength': 1, 'maxLength': 100},
                            }, 'required': ['value', 'label'], 'additionalProperties': False}},
                        'initial_value': {'anyOf': [
                            {'type': 'string', 'maxLength': 2000}, {'type': 'integer'},
                            {'type': 'number'}, {'type': 'boolean'}]},
                        'placeholder': {'type': 'string', 'maxLength': 200},
                        'help_text': {'type': 'string', 'maxLength': 300},
                    }, 'required': ['key', 'label', 'type', 'required'], 'additionalProperties': False,
                }},
            }, ['title', 'purpose', 'fields']),
            ('project_capabilities', '查看当前用户可用的业务能力、模块、操作和字段契约，支持关键词检索和分页。', {
                'query': {'type': 'string', 'maxLength': 100}, 'offset': {'type': 'integer', 'minimum': 0},
            }, []),
            ('business_query_schema', '查看资源支持的查询操作和筛选字段。查询前先查看，不得猜测字段。', {
                'resource': {'type': 'string', 'enum': readable},
            }, ['resource']),
            ('business_query', '查询真实业务数据，复用当前用户的数据权限。跨模块可多次调用；不要把部分分页结果说成全部。', {
                'resource': {'type': 'string', 'enum': readable},
                'operation': {'type': 'string', 'enum': ['list', 'count', 'summary']}, 'filters': {'type': 'object'},
            }, ['resource', 'operation']),
            ('business_action_schema', '查看写操作的允许字段和必填信息。必须先查询真实目标 ID，再准备操作。', {
                'new_report': {'type': 'boolean', 'description': '根据本次提供的内容新建并提交工作汇报'},
                'resource': {'type': 'string', 'enum': writable}, 'operation': {'type': 'string', 'enum': ['create', 'update', 'delete', 'approve', 'reject', 'submit', 'publish', 'withdraw', 'stock']},
            }, ['resource', 'operation']),
            ('business_prepare', '校验并预览新增、编辑、删除、审批等操作，每次一条记录。用户明确确认后才写入。缺失信息应询问用户。', {
                'new_report': {'type': 'boolean', 'description': '根据本次提供的内容新建并提交工作汇报'},
                'resource': {'type': 'string', 'enum': writable}, 'operation': {'type': 'string', 'enum': ['create', 'update', 'delete', 'approve', 'reject', 'submit', 'publish', 'withdraw', 'stock']},
                'object_ids': {'type': 'array', 'items': OBJECT_ID_SCHEMA, 'maxItems': 1},
                'changes': {'type': 'object'},
            }, ['resource', 'operation']),
            ('business_batch_prepare', '为批量修改、删除或流转展示可多选、全选的变更列表。必须提供查询得到的真实 ID 或明确筛选条件；最多100条，全部预览后由用户勾选确认，工具不会写入。', {
                'resource': {'type': 'string', 'enum': writable},
                'operation': {'type': 'string', 'enum': ['update', 'delete', 'approve', 'reject', 'submit', 'publish', 'withdraw', 'stock']},
                'object_ids': {'type': 'array', 'items': OBJECT_ID_SCHEMA, 'minItems': 1, 'maxItems': 100},
                'filters': {'type': 'object'}, 'changes': {'type': 'object'},
            }, ['resource', 'operation']),
            ('native_batch_prepare', '为原生业务多条数据库写入展示可选择确认列表。先查每项字段契约及真实目标；禁止外部服务和查询；最多100项，不执行写入。', {
                'items': {'type': 'array', 'minItems': 1, 'maxItems': 100, 'items': {
                    'type': 'object', 'properties': {'operation_name': {'type': 'string'}, 'arguments': {'type': 'object'}},
                    'required': ['operation_name', 'arguments'], 'additionalProperties': False}},
            }, ['items']),
            ('knowledge_search', '检索当前用户可见的知识库，返回有引用的回答。', {
                'question': {'type': 'string', 'minLength': 1, 'maxLength': 4000},
                'knowledge_base_ids': {'type': 'array', 'items': {'type': 'integer', 'minimum': 1}, 'maxItems': 20},
            }, ['question']),
            ('ui_action', '执行用户明确请求的安全界面操作。页面总结应直接基于当前页面内容回答。', {
                'action': {'type': 'string', 'enum': ['ui_refresh', 'ui_back', 'ui_open_assistant', 'ui_theme_dark', 'ui_theme_light']},
            }, ['action']),
            ('native_operation_schema', '查看已接入原生业务操作的字段和权限契约。', {
                'operation_name': {'type': 'string', 'enum': sorted({item['resource'].removeprefix('native:') for item in capabilities if item['resource'].startswith('native:')})},
            }, ['operation_name']),
            ('native_operation', '读取业务数据，或为新增、编辑和业务流转生成待确认预览；确认后调用原生接口。', {
                'operation_name': {'type': 'string', 'enum': sorted({item['resource'].removeprefix('native:') for item in capabilities if item['resource'].startswith('native:')})}, 'arguments': {'type': 'object'},
            }, ['operation_name', 'arguments']),
        ]
        if not all(resource in readable for resource in ('customer', 'order')):
            definitions = [item for item in definitions if item[0] != 'customer_deal_ranking']
        for definition in definitions:
            if compact and definition[0] in {'native_operation', 'native_operation_schema'}:
                definition[2]['operation_name'].pop('enum', None)
                definition[2]['operation_name']['description'] = '必须使用 project_capabilities 返回的真实操作名称；执行时再次按当前用户权限校验。'
        return [{'name': name, 'description': description,
                 'inputSchema': {'type': 'object', 'properties': properties, 'required': required, 'additionalProperties': False},
                 'annotations': {'readOnlyHint': name not in {'business_prepare', 'business_batch_prepare', 'native_batch_prepare', 'ui_action', 'native_operation'},
                                 'destructiveHint': False, 'openWorldHint': False}}
                for name, description, properties, required in definitions]

    def call_tool(self, user, name, arguments):
        tools = {tool['name']: tool for tool in self.list_tools(user)}
        if name not in tools:
            raise PermissionError('未登录或工具不可用')
        validate_input(arguments, tools[name]['inputSchema'])
        if name == 'customer_deal_ranking':
            return query_service.customer_deal_ranking(user, arguments.get('filters') or {})
        if name == 'request_input':
            from apps.ai.services.chat_input import prepare_custom_input
            return prepare_custom_input(user, arguments)
        if name == 'business_batch_prepare':
            from apps.ai.services.batch_operations import prepare_business_batch
            return prepare_business_batch(self, user, arguments)
        if name == 'native_batch_prepare':
            from apps.ai.services.batch_operations import prepare_batch
            return prepare_batch(self, user, [{'tool': 'native_operation', 'arguments': item}
                                              for item in arguments['items']])
        if name == 'project_capabilities':
            query = arguments.get('query', '').lower()
            items = [item for item in self.capabilities(user) if not query or query in json.dumps(item, ensure_ascii=False).lower()]
            offset = arguments.get('offset', 0)
            return {'success': True, 'items': items[offset:offset + 20], 'total': len(items),
                    'next_offset': offset + 20 if offset + 20 < len(items) else None}
        if name == 'knowledge_search':
            from apps.ai.services.rag_service import rag_service

            if not module_enabled('ai_knowledge_base'):
                raise PermissionError('AI 知识库模块已停用')
            return {'success': True, **rag_service.query(user, arguments['question'], knowledge_base_ids=arguments.get('knowledge_base_ids'))}
        if name == 'ui_action':
            return {'success': True, 'intent_type': 'UI_ACTION', 'ui_action': arguments['action'],
                    'requires_client_action': True, 'message': '已识别界面操作'}
        if name.startswith('native_operation'):
            from apps.ai.services.native_mcp import native_mcp_registry

            operation_name = arguments['operation_name']
            if name == 'native_operation_schema':
                return {'success': True, **native_mcp_registry.schema(user, operation_name)}
            contract = native_mcp_registry.schema(user, operation_name)
            if contract['write']:
                from apps.ai.services.chat_input import input_form
                form = input_form(user, name, arguments, arguments['arguments'],
                                  contract['input_schema'], 'arguments', contract['label'])
                if form:
                    return form
            try:
                return native_mcp_registry.prepare(user, operation_name, arguments['arguments'])
            except (ObjectDoesNotExist, Http404, PermissionDenied):
                return {'success': False, 'message': '目标不存在或不在当前用户可操作的数据范围内'}
        resource = arguments['resource']
        if name.startswith('business_query'):
            if not query_service.check_permission(user, resource):
                raise PermissionError('当前用户没有该数据查询权限')
            schema = self.query_schema(resource)
            if name == 'business_query_schema':
                return {'success': True, **schema}
            operation = arguments['operation']
            if operation not in schema['operations']:
                raise ValueError('该资源不支持此查询操作')
            filters = arguments.get('filters', {})
            validate_input(filters, schema['filters'])
            intent = query_service._map_data_type_to_specific_intent(resource, operation, filters)
            if not query_service.check_permission(user, intent):
                raise PermissionError('当前用户没有该查询权限')
            data = query_service.execute_query(intent, filters, user)
            if isinstance(data, dict) and data.get('type') == 'error':
                return {'success': False, 'message': data.get('message', '业务查询失败')}
            return {'success': True, 'data': data, 'components': query_service.build_result_components(data), 'result': query_service.format_result(data)}
        operation = arguments['operation']
        capability = next((item for item in self.capabilities(user) if item['intent_mode'] == 'write'
                           and item['resource'] == resource and operation in item['operations']), None)
        if capability is None:
            raise PermissionError('当前用户没有该操作权限或该操作尚未接入')
        from apps.ai.services.confirmation_service import confirmation_service

        normalized_resource, context = confirmation_service._normalize_resource(resource, {})
        context['execution_source'] = 'mcp'
        context['mcp_resource'] = resource
        adapter = AIActionGateway().get_adapter(normalized_resource)
        new_report = arguments.get('new_report', False)
        if new_report and (resource != 'work_report' or operation != 'submit' or arguments.get('object_ids')):
            raise ValueError('新建并提交只适用于无既有目标的工作汇报')
        if name == 'business_prepare' and operation != 'create' and not new_report and not arguments.get('object_ids'):
            raise ValueError('请指定已有目标；根据所给内容新写汇报请使用 new_report=true')
        if new_report and not any(item['resource'] == resource and item['intent_mode'] == 'write'
                                  and 'create' in item['operations'] for item in self.capabilities(user)):
            raise PermissionError('当前用户没有新建汇报权限')
        schema = self.action_schema(resource, 'create' if new_report else operation, adapter)
        if resource == 'work_report' and operation == 'submit':
            schema['properties']['reviewer_id'] = {'type': 'integer', 'minimum': 1, 'description': '提交给', 'lookup': 'report_reviewer'}
            schema['required'].append('reviewer_id')
        if name == 'business_action_schema':
            return {'success': True, 'resource': resource, 'operation': operation, 'changes': schema,
                    'requires_object_id': operation != 'create' and not new_report, 'requires_confirmation': True}
        changes = arguments.get('changes', {})
        if name == 'business_prepare':
            from apps.ai.services.chat_input import input_form
            form = input_form(user, name, arguments, changes, schema, 'changes', capability['label'])
            if form:
                return form
        validate_input(changes, schema)
        if resource == 'work_report' and operation == 'submit':
            changes = dict(changes)
            context['report_reviewer_id'] = changes.pop('reviewer_id')
            if new_report:
                operation = 'create'
        ids = arguments.get('object_ids', [])
        if (operation == 'create' and ids) or (operation != 'create' and len(ids) != 1):
            raise ValueError('新增不能指定目标 ID，其他操作必须且只能指定一个真实目标 ID')
        if operation == 'update' and not changes:
            raise ValueError('编辑操作必须提供需要修改的字段')
        action = AIActionRequest(resource=normalized_resource, operation=operation, object_ids=ids, changes=changes, context=context)
        try:
            preview = adapter.preview(action, user)
            if preview.get('success') and operation != 'create':
                records = [{key: change[key] for key in ('app_label', 'model_name', 'object_pk')}
                           for change in preview.get('change_set') or []
                           if all(change.get(key) for key in ('app_label', 'model_name', 'object_pk'))]
                if not records:
                    return {'success': False, 'message': '该操作缺少可校验的目标记录，暂不能执行'}
                with transaction.atomic():
                    context['record_versions'] = [{**record, 'version': locked_record_version(record)} for record in records]
                    # Rebuild the visible preview while the same target rows are locked.
                    preview = adapter.preview(action, user)
        except ObjectDoesNotExist:
            return {'success': False, 'message': '目标不存在或不在当前用户可操作的数据范围内'}
        except (ValidationError, TypeError, ValueError):
            return {'success': False, 'message': '字段值无效，请按字段契约补全并检查数据格式'}
        if not preview.get('success'):
            return preview
        action_label = {'create': '新增', 'update': '修改', 'delete': '删除', 'approve': '通过',
                        'reject': '驳回', 'submit': '提交', 'publish': '发布', 'withdraw': '撤回', 'stock': '执行出入库'}.get(operation, operation)
        if new_report:
            action_label = '新建并提交'
        message = f"请核对{action_label}{capability['label']}的变更预览，确认后才会写入。"
        rows = []
        for change in preview.get('change_set') or []:
            before, after = change.get('before_snapshot') or {}, change.get('after_snapshot') or {}
            model = apps.get_model(change['app_label'], change['model_name']) if change.get('app_label') and change.get('model_name') else None
            for field in change.get('changed_fields') or []:
                if field in {'user_id', 'creator_id', 'created_by_id'} and field not in changes:
                    continue
                model_field = None
                if model:
                    try:
                        model_field = model._meta.get_field(field.removesuffix('_id') if field.endswith('_id') else field)
                    except FieldDoesNotExist:
                        pass
                rows.append({'record': '新增' if change.get('object_pk') == 'NEW' else str(change.get('object_pk', '')),
                             'field': str(model_field.verbose_name) if model_field else field,
                             'before': preview_value(before.get(field), model_field),
                             'after': '删除记录' if change.get('change_type') == 'delete' else preview_value(after.get(field), model_field)})
        return {'success': True, 'requires_confirmation': True,
                'intent_type': {'create': 'DATA_CREATE', 'delete': 'DATA_DELETE'}.get(operation, 'DATA_UPDATE'),
                'action': operation, 'data_type': resource,
                'action_plan': {'resource': normalized_resource, 'operation': operation, 'object_ids': ids,
                                'changes': changes, 'filters': {}, 'context': context},
                'change_set': preview.get('change_set') or [], 'message': message,
                'components': [{'type': 'table', 'title': '变更预览', 'columns': [
                    {'key': key, 'label': label} for key, label in
                    [('record', '记录'), ('field', '字段'), ('before', '变更前'), ('after', '变更后')]
                ], 'rows': rows}],
                'task': {'type': 'business_handoff', 'execution_mode': 'mcp_preview',
                         'title': action_label + capability['label'], 'module': capability['module'],
                         'data_type': resource, 'action': operation, 'enabled': True,
                         'resource_label': capability['label'], 'action_label': action_label,
                         'safety_notice': '确认有效期为10分钟；执行时再次检查权限。执行后需通过业务流程更正。'},
                'confirmation': {'required': True, 'message': message}}

    def action_schema(self, resource, operation, adapter):
        schema = project_mcp_service._build_write_input_schema(resource, operation)
        properties = {key: value for key, value in schema['properties'].items() if key != 'object_ids'}
        required = [key for key in schema['required'] if key != 'object_ids']
        model = {'finance_invoice': 'invoice', 'invoice': 'invoice', 'payment': 'payment',
                 'finance_income': 'income', 'income': 'income', 'finance_order_record': 'order_record',
                 'finance': 'expense', 'expense': 'expense', 'finance_expense': 'expense'}.get(resource)
        if model:
            form_class = adapter.mcp_forms().get(model)
            if form_class:
                from django import forms

                form = form_class()
                model_adapter = SimpleNamespace(_get_model=lambda: form_class._meta.model)
                properties = {key: project_mcp_service._field_schema(model_adapter, key) for key in form.fields}
                for key, field in form.fields.items():
                    if isinstance(field, forms.ModelChoiceField):
                        properties[key] = {'type': ['integer', 'null'], 'description': str(field.label or key)}
                    elif not properties[key]:
                        properties[key] = {'type': 'string', 'description': str(field.label or key)}
                required = [key for key, field in form.fields.items() if field.required] if operation == 'create' else []
        if resource in {'disk', 'disk_folder', 'disk_share'}:
            fields = {'disk': {'name', 'folder_id'}, 'disk_folder': {'name', 'parent_id'}, 'disk_share': adapter.SHARE_ALLOWED_FIELDS}[resource]
            properties = {key: {} for key in fields}
        if operation == 'delete':
            properties, required = {}, []
        if operation == 'create':
            config = getattr(adapter, 'CONFIG', {}).get(resource, {})
            required = sorted(set(required) | set(config.get('required_create_fields', [])))
            required = sorted(set(required) | set(getattr(adapter, 'required_fields', {}).get(resource, [])))
            if model == 'order_record':
                required = ['order_id', 'total_amount']
        if resource in {'approval', 'approval_task'} and operation in {'approve', 'reject', 'withdraw'}:
            properties, required = {'comment': {'type': 'string', 'maxLength': 4000}}, []
        elif operation not in {'create', 'update', 'delete'}:
            properties = {key: value for key, value in properties.items()
                          if key in ({'handle_remark'} if resource == 'alert' else set())}
            required = []
        return {'type': 'object', 'properties': properties, 'required': required, 'additionalProperties': False}

    @staticmethod
    @lru_cache(maxsize=128)
    def query_schema(resource):
        operations, keys = [], set()
        for operation in ('list', 'count', 'summary'):
            intent = query_service._map_data_type_to_specific_intent(resource, operation)
            if intent and intent in query_service.intent_handlers:
                operations.append(operation)
                keys.update(query_filter_keys(query_service.intent_handlers[intent].__name__))
        properties = {key: {} for key in sorted(keys - {'composite_query', 'write_intent', 'candidate_data_types'})}
        properties.update({'page': {'type': 'integer', 'minimum': 1}, 'page_size': {'type': 'integer', 'minimum': 1, 'maximum': 100}})
        # Alert status is normalized inside _filter_alert_queryset rather than
        # accessed directly by the list handler, so handler introspection does
        # not discover it. Keep the public contract aligned with that filter.
        if resource == 'alert':
            properties['status'] = {'type': 'string', 'enum': ['pending', 'processed', 'ignored']}
        return {'resource': resource, 'operations': operations,
                'filters': {'type': 'object', 'properties': properties, 'additionalProperties': False}}


@lru_cache(maxsize=256)
def query_filter_keys(method_name):
    # ponytail: handler-derived names cover current queries; replace with explicit schemas as contracts grow.
    visited, keys = set(), set()

    def visit(name):
        if name in visited or not hasattr(query_service, name):
            return
        visited.add(name)
        tree = ast.parse(dedent(inspect.getsource(getattr(type(query_service), name))))
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                owner = ast.unparse(node.func.value)
                if owner == 'entities' and node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
                    keys.add(node.args[0].value)
                elif owner in {'self', 'cls'} and node.func.attr.startswith('_'):
                    visit(node.func.attr)
            elif isinstance(node, ast.Subscript) and isinstance(node.value, ast.Name) and node.value.id == 'entities' and isinstance(node.slice, ast.Constant):
                keys.add(node.slice.value)

    visit(method_name)
    return frozenset(keys)


def validate_input(value, schema):
    """Validate the JSON Schema subset emitted here without an extra dependency."""
    if 'anyOf' in schema:
        for candidate in schema['anyOf']:
            try:
                validate_input(value, candidate)
                return
            except ValueError:
                continue
        raise ValueError('参数不符合允许的格式或类型')
    types = {'object': isinstance(value, dict), 'array': isinstance(value, list), 'string': isinstance(value, str),
             'integer': type(value) is int, 'number': type(value) in (int, float) and math.isfinite(value),
             'boolean': type(value) is bool, 'null': value is None}
    kinds = schema.get('type', [])
    kinds = [kinds] if isinstance(kinds, str) else kinds
    if kinds and not any(types.get(kind, False) for kind in kinds):
        raise ValueError(f'参数类型必须为 {kinds}')
    if 'enum' in schema and value not in schema['enum']:
        raise ValueError('参数不在允许范围内')
    if 'const' in schema and value != schema['const']:
        raise ValueError('参数不符合固定值')
    if isinstance(value, str) and schema.get('pattern') and not re.search(schema['pattern'], value):
        raise ValueError('参数格式不符合要求')
    if type(value) in (int, float) and (('exclusiveMinimum' in schema and value <= schema['exclusiveMinimum']) or ('exclusiveMaximum' in schema and value >= schema['exclusiveMaximum'])):
        raise ValueError('参数超出允许范围')
    if schema.get('format') == 'uuid' and value is not None:
        try:
            UUID(value)
        except (ValueError, TypeError, AttributeError):
            raise ValueError('UUID 格式无效') from None
    if type(value) in (int, float) and (not math.isfinite(value) or value < schema.get('minimum', value) or value > schema.get('maximum', value)):
        raise ValueError('参数超出允许范围')
    if isinstance(value, (str, list)):
        suffix = 'Length' if isinstance(value, str) else 'Items'
        if len(value) < schema.get('min' + suffix, 0) or len(value) > schema.get('max' + suffix, len(value)):
            raise ValueError('参数长度超出允许范围')
    if isinstance(value, list):
        for item in value:
            validate_input(item, schema.get('items', {}))
    if isinstance(value, dict):
        properties = schema.get('properties', {})
        if schema.get('additionalProperties') is False and set(value) - set(properties):
            raise ValueError('包含不支持的参数: ' + ', '.join(sorted(set(value) - set(properties))))
        if set(schema.get('required', [])) - set(value):
            raise ValueError('缺少必要参数: ' + ', '.join(sorted(set(schema['required']) - set(value))))
        for key, item in value.items():
            validate_input(item, properties.get(key, {}))


def tool_result(payload):
    serialized = json.dumps(payload, ensure_ascii=False, cls=DjangoJSONEncoder, allow_nan=False)
    return {'content': [{'type': 'text', 'text': serialized}], 'structuredContent': json.loads(serialized),
            'isError': payload.get('success') is False}


def locked_record_version(record):
    model = apps.get_model(record['app_label'], record['model_name'])
    values = model._base_manager.select_for_update().values().get(pk=record['object_pk'])
    for relation in record.get('relations', []):
        field = model._meta.get_field(relation)
        if not field.auto_created or not (field.one_to_many or field.one_to_one):
            raise ValueError('不支持的目标明细关系')
        values['related.' + relation] = list(field.related_model._base_manager.select_for_update().filter(
            **{field.field.attname: record['object_pk']}).order_by('pk').values())
    for field in model._meta.many_to_many:
        through = field.remote_field.through
        values['m2m.' + field.name] = list(through._base_manager.select_for_update().filter(
            **{field.m2m_field_name(): record['object_pk']}).order_by('pk').values())
    encoded = json.dumps(values, sort_keys=True, cls=DjangoJSONEncoder, allow_nan=False)
    return hashlib.sha256(encoded.encode('utf-8')).hexdigest()


def preview_value(value, model_field=None):
    if value is None or value == '':
        return '未设置'
    if value == 'NOW':
        return '执行时'
    if isinstance(value, bool):
        return '是' if value else '否'
    if model_field and model_field.choices:
        for key, label in model_field.flatchoices:
            if key == value:
                return str(label)
    if isinstance(value, (list, dict)):
        return json.dumps(value, ensure_ascii=False, cls=DjangoJSONEncoder)
    return value.isoformat() if hasattr(value, 'isoformat') else str(value)


project_mcp_runtime = ProjectMCPRuntime()
