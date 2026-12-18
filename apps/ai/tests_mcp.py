import json
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from django.contrib.auth import get_user_model
from django.test import Client, RequestFactory, SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.ai.services.mcp_runtime import ProjectMCPRuntime, query_filter_keys, validate_input


def login_user(**kwargs):
    return SimpleNamespace(id=7, pk=7, username='tester', is_authenticated=True,
                           is_active=True, status=1, is_superuser=False,
                           has_perm=lambda _code: False, **kwargs)


class MCPRuntimeTests(SimpleTestCase):
    def setUp(self):
        self.runtime = ProjectMCPRuntime()
        self.user = login_user()
        self.module_patch = patch('apps.ai.services.mcp_runtime.module_enabled', return_value=True)
        self.module_patch.start()
        self.addCleanup(self.module_patch.stop)

    def test_private_tools_are_not_available_without_active_login(self):
        for user in [SimpleNamespace(is_authenticated=False), SimpleNamespace(is_authenticated=True, is_active=False)]:
            self.assertEqual(self.runtime.list_tools(user), [])
            with self.assertRaises(PermissionError):
                self.runtime.call_tool(user, 'business_query', {})

    def test_catalog_uses_login_permissions_and_never_exposes_model_credentials(self):
        catalog = self.runtime.capabilities(self.user)
        self.assertFalse(any(item['resource'] == 'customer' for item in catalog))
        self.assertTrue(any(item['resource'] == 'personal_note' for item in catalog))
        self.user.has_perm = lambda _code: True
        catalog = self.runtime.capabilities(self.user)
        self.assertTrue(any(item['resource'] == 'customer' for item in catalog))
        self.assertFalse(any(item['resource'] == 'ai_model_config' and item['intent_mode'] == 'write' for item in catalog))
        self.assertFalse(any(item['id'] == 'write.project.create' for item in catalog))
        self.assertFalse(any(item['resource'] in {'stockin', 'stockout', 'finance_bank_transaction'}
                             and item['intent_mode'] == 'write' for item in catalog))

    def test_model_permission_aliases_follow_role_editor_permissions(self):
        self.user.has_perm = lambda permission: permission == 'user.view_customer_order'

        catalog = self.runtime.capabilities(self.user)

        self.assertTrue(any(item['resource'] == 'order' and item['intent_mode'] == 'query'
                            for item in catalog))
        self.assertFalse(any(item['resource'] == 'customer' and item['intent_mode'] == 'query'
                             for item in catalog))

    def test_schema_uses_real_handler_filters(self):
        keys = query_filter_keys('handle_order_list')
        self.assertIn('customer_id', keys)
        self.assertIn('customer_name', keys)
        self.assertIn('time_range', keys)
        schema = self.runtime.query_schema('order')
        self.assertEqual(set(schema['operations']), {'list', 'count', 'summary'})

    def test_arguments_cannot_change_identity_or_inject_orm_filters(self):
        self.user.has_perm = lambda _code: True
        for args in [
            {'resource': 'customer', 'operation': 'list', 'user_id': 1},
            {'resource': 'customer', 'operation': 'list', 'filters': {'password__contains': 'x'}},
            {'resource': 'customer', 'operation': 'list', 'filters': {'page_size': 101}},
            {'resource': 'customer', 'operation': 'list', 'filters': {'page': True}},
        ]:
            with self.subTest(args=args), self.assertRaises(ValueError):
                self.runtime.call_tool(self.user, 'business_query', args)

    def test_array_and_boolean_types_are_validated(self):
        for value in [[True], ['1'], 1]:
            with self.assertRaises(ValueError):
                validate_input(value, {'type': 'array', 'items': {'type': 'integer'}})

    def test_query_executes_existing_service_as_the_same_user(self):
        self.user.has_perm = lambda _code: True
        data = {'type': 'count', 'value': 4, 'data_type': 'customer'}
        with patch('apps.ai.services.mcp_runtime.query_service.execute_query', return_value=data) as execute:
            result = self.runtime.call_tool(self.user, 'business_query', {'resource': 'customer', 'operation': 'count'})
        execute.assert_called_once_with('customer_count', {}, self.user)
        self.assertEqual(result['data'], data)

    def test_prepare_only_previews_one_validated_record(self):
        self.user.has_perm = lambda _code: True
        adapter = MagicMock()
        adapter.preview.return_value = {'success': True, 'change_set': [{
            'app_label': 'customer', 'model_name': 'Customer', 'object_pk': '12', 'changed_fields': ['name'],
        }]}
        with patch('apps.ai.services.mcp_runtime.AIActionGateway.get_adapter', return_value=adapter), \
                patch('apps.ai.services.mcp_runtime.locked_record_version', return_value='version'), \
                patch('django.db.transaction.Atomic.__enter__'), patch('django.db.transaction.Atomic.__exit__', return_value=False):
            result = self.runtime.call_tool(self.user, 'business_prepare', {
                'resource': 'customer', 'operation': 'update', 'object_ids': [12], 'changes': {'name': '新名称'},
            })
        self.assertTrue(result['requires_confirmation'])
        self.assertEqual(result['action_plan']['object_ids'], [12])
        self.assertEqual(result['action_plan']['changes'], {'name': '新名称'})
        adapter.execute.assert_not_called()
        self.assertIs(adapter.preview.call_args.args[1], self.user)

    def test_multiple_record_ids_are_rejected_instead_of_silently_updating_first(self):
        self.user.has_perm = lambda _code: True
        with self.assertRaises(ValueError):
            self.runtime.call_tool(self.user, 'business_prepare', {
                'resource': 'customer', 'operation': 'delete', 'object_ids': [1, 2],
            })


class MCPTransportTests(SimpleTestCase):
    def setUp(self):
        from apps.ai.views import ProjectMCPToolsAPIView

        self.view = ProjectMCPToolsAPIView.as_view()
        self.factory = RequestFactory()
        self.user = login_user()

    def call(self, payload, **headers):
        request = self.factory.post('/ai/mcp/tools/', json.dumps(payload), content_type='application/json', **headers)
        request.user = self.user
        return self.view(request)

    def test_initialization_and_ping_use_standard_result_envelopes(self):
        response = self.call({'jsonrpc': '2.0', 'id': 1, 'method': 'initialize', 'params': {'protocolVersion': '2025-06-18'}})
        body = json.loads(response.content)
        self.assertEqual(body['id'], 1)
        self.assertEqual(body['result']['protocolVersion'], '2025-06-18')
        self.assertIn('tools', body['result']['capabilities'])
        response = self.call({'jsonrpc': '2.0', 'id': 2, 'method': 'ping'})
        self.assertEqual(json.loads(response.content)['result'], {})

    def test_invalid_requests_and_cross_site_origin_are_rejected(self):
        for payload in [[], None, 1, {'method': 'ping'}, {'jsonrpc': '2.0', 'id': 1, 'method': 'ping', 'params': []}]:
            with self.subTest(payload=payload):
                self.assertEqual(self.call(payload).status_code, 400)
        self.assertEqual(self.call({'jsonrpc': '2.0', 'id': 1, 'method': 'ping'}, HTTP_ORIGIN='https://evil.example').status_code, 403)

    def test_notifications_cannot_execute_tools(self):
        with patch('apps.ai.services.mcp_runtime.project_mcp_runtime.call_tool') as call:
            response = self.call({'jsonrpc': '2.0', 'method': 'tools/call', 'params': {'name': 'business_prepare'}})
        self.assertEqual(response.status_code, 202)
        call.assert_not_called()

    def test_tool_errors_use_mcp_content_and_is_error(self):
        with patch('apps.ai.services.mcp_runtime.project_mcp_runtime.call_tool', side_effect=PermissionError('没有权限')):
            response = self.call({'jsonrpc': '2.0', 'id': 4, 'method': 'tools/call', 'params': {'name': 'business_query'}})
        result = json.loads(response.content)['result']
        self.assertTrue(result['isError'])
        self.assertEqual(json.loads(result['content'][0]['text']), result['structuredContent'])

    def test_prepare_persists_a_confirmation_without_executing(self):
        payload = {'success': True, 'requires_confirmation': True, 'action_plan': {'resource': 'customer'},
                   'confirmation': {'required': True}}
        operation = SimpleNamespace(id=3, confirmation_token='human-confirmation')
        with patch('apps.ai.services.mcp_runtime.project_mcp_runtime.call_tool', return_value=payload), \
                patch('apps.ai.services.operation_service.operation_service.create_preview_operation', return_value=operation) as create:
            response = self.call({'jsonrpc': '2.0', 'id': 1, 'method': 'tools/call', 'params': {'name': 'business_prepare'}})
        result = json.loads(response.content)['result']['structuredContent']
        self.assertEqual(result['operation_id'], 3)
        create.assert_called_once()


class MCPAssistantTests(SimpleTestCase):
    def test_compatibility_recognition_failure_does_not_offer_guessed_actions(self):
        from apps.ai.services.intent_recognition_service import intent_recognition_service

        with patch.object(intent_recognition_service.classifier, 'classify_intent', side_effect=ValueError('invalid')):
            result = intent_recognition_service.recognize_intent(login_user(), '删除客户')
        self.assertIsNone(result['intent'])
        self.assertFalse(result['requires_confirmation'])
        self.assertEqual(result['fallback_options'], [])
        classifier_error = intent_recognition_service.classifier._create_error_result('删除客户')
        self.assertEqual(classifier_error['source'], 'unavailable')
        self.assertFalse(classifier_error['requires_confirmation'])
        self.assertEqual(classifier_error['fallback_options'], [])

    def test_tool_request_uses_selected_runtime_model(self):
        from apps.ai.models import AIModelConfig
        from apps.ai.utils.ai_client import AIClient

        config = AIModelConfig(name='selected', api_base='https://model.example/v1', api_key='test-key', model_names=['selected-model'])
        client = AIClient.from_config(config.to_runtime_config())
        response = SimpleNamespace(json=lambda: {'choices': [{'finish_reason': 'stop', 'message': {'content': '完成'}}]})
        with patch.object(client, '_make_request', return_value=response) as request:
            self.assertEqual(client.tool_completion([{'role': 'user', 'content': '查询'}], [])['content'], '完成')
        self.assertEqual(request.call_args.kwargs['json']['model'], 'selected-model')
        self.assertFalse(request.call_args.kwargs['json']['parallel_tool_calls'])

    def test_tool_request_supports_local_ollama_without_api_key(self):
        from apps.ai.models import AIModelConfig
        from apps.ai.utils.ai_client import AIClient

        config = AIModelConfig(
            name='本机 Ollama',
            api_base='http://127.0.0.1:11434/v1',
            api_key='',
            model_names=['qwen3:8b'],
        )
        client = AIClient.from_config(config.to_runtime_config())
        response = SimpleNamespace(json=lambda: {
            'message': {'tool_calls': [{'id': 'call-1', 'function': {
                'name': 'project_capabilities', 'arguments': {},
            }}]},
        })
        with patch.object(client, '_make_request', return_value=response) as request:
            result = client.tool_completion([{'role': 'user', 'content': '有哪些功能'}], [])

        self.assertEqual(result['tool_calls'][0]['function']['name'], 'project_capabilities')
        self.assertEqual(request.call_args.args[1], 'http://127.0.0.1:11434/api/chat')
        self.assertFalse(request.call_args.kwargs['json']['think'])
        self.assertNotIn('Authorization', request.call_args.kwargs['headers'])

    def test_remote_openai_compatible_tool_request_still_requires_api_key(self):
        from apps.ai.utils.ai_client import AIClient, AIClientError

        client = AIClient.from_config({
            'api_base': 'https://model.example/v1',
            'api_key': '',
            'model_name': 'remote-model',
        })
        with self.assertRaises(AIClientError):
            client.tool_completion([{'role': 'user', 'content': '查询'}], [])

    def test_chat_request_supports_local_ollama_without_api_key(self):
        from apps.ai.models import AIModelConfig
        from apps.ai.utils.ai_client import AIClient

        config = AIModelConfig(
            name='本机 Ollama',
            api_base='http://localhost:11434/v1',
            api_key='',
            model_names=['qwen3:8b'],
        )
        client = AIClient.from_config(config.to_runtime_config())
        response = SimpleNamespace(json=lambda: {
            'choices': [{'message': {'content': '可以使用本机模型'}}],
        })
        with patch.object(client, '_make_request', return_value=response) as request:
            self.assertEqual(
                client.chat_completion([{'role': 'user', 'content': '测试'}]),
                '可以使用本机模型',
            )

        self.assertNotIn('Authorization', request.call_args.kwargs['headers'])

    def test_local_ollama_config_validation_does_not_require_api_key(self):
        from apps.ai.models import AIModelConfig
        from apps.ai.utils.ai_config_manager import AIConfigManager, validate_model_config

        config = AIModelConfig(
            name='本机 Ollama',
            api_base='http://127.0.0.1:11434/v1',
            api_key='',
            model_names=['qwen3:8b'],
            is_active=True,
        )
        with patch('apps.ai.utils.ai_client.AIClient') as client_class:
            client_class.return_value.chat_completion.return_value = '连接正常'
            result = validate_model_config(config)

        self.assertTrue(result['success'], result)

        manager = AIConfigManager()
        manager.get_config = lambda config_id: config.to_runtime_config()
        self.assertTrue(manager.validate_config(config.pk)['valid'])

    def test_model_absence_does_not_guess_business_intent(self):
        from apps.ai.services.mcp_assistant import mcp_assistant

        with patch('apps.ai.services.mcp_assistant.AIModelConfig.get_latest_chat_runtime_config', return_value=None), \
                patch('apps.ai.services.mcp_runtime.project_mcp_runtime.call_tool') as call:
            result = mcp_assistant.process(login_user(), '删除所有客户')
        self.assertFalse(result['success'])
        self.assertFalse(result['requires_confirmation'])
        call.assert_not_called()

    def test_model_drives_tool_loop_and_receives_actual_query_result(self):
        from apps.ai.services.mcp_assistant import mcp_assistant

        client = MagicMock()
        client.tool_completion.side_effect = [
            {'tool_calls': [{'id': 'call-1', 'type': 'function', 'function': {'name': 'business_query', 'arguments': '{"resource":"customer","operation":"count"}'}}]},
            {'content': '共有4个客户'},
        ]
        with patch('apps.ai.services.mcp_assistant.AIModelConfig.get_latest_chat_runtime_config', return_value={'model_name': 'test-model'}), \
                patch('apps.ai.services.mcp_assistant.AIClient.from_config', return_value=client), \
                patch('apps.ai.services.mcp_runtime.project_mcp_runtime.list_tools', return_value=[]), \
                patch('apps.ai.services.mcp_runtime.project_mcp_runtime.call_tool', return_value={'success': True, 'data': {'value': 4}}) as call:
            result = mcp_assistant.process(login_user(), '有几个客户')
        self.assertTrue(result['success'])
        self.assertEqual(result['message'], '共有4个客户')
        self.assertEqual(call.call_args.args[0].pk, 7)
        self.assertEqual(client.tool_completion.call_count, 2)

    def test_compound_query_cannot_answer_before_each_resource_is_queried(self):
        from apps.ai.services.mcp_assistant import mcp_assistant

        client = MagicMock()
        client.tool_completion.side_effect = [
            {'tool_calls': [{'id': 'inventory', 'type': 'function', 'function': {
                'name': 'business_query', 'arguments': '{"resource":"inventory","operation":"list"}'}}]},
            {'content': '库存没有预警，建议尝试其他筛选条件。'},
            {'tool_calls': [{'id': 'alert', 'type': 'function', 'function': {
                'name': 'business_query', 'arguments': '{"resource":"alert","operation":"list"}'}}]},
            {'content': '库存和未处理预警均已查询。'},
        ]
        tools = [{'name': 'business_query', 'description': '', 'inputSchema': {
            'type': 'object', 'properties': {'resource': {'type': 'string', 'enum': ['inventory', 'alert']}},
            'required': ['resource'], 'additionalProperties': False,
        }}]
        with patch('apps.ai.services.mcp_assistant.AIModelConfig.get_latest_chat_runtime_config', return_value={'model_name': 'test-model'}), \
                patch('apps.ai.services.mcp_assistant.AIClient.from_config', return_value=client), \
                patch('apps.ai.services.mcp_runtime.project_mcp_runtime.list_tools', return_value=tools), \
                patch('apps.ai.services.mcp_runtime.project_mcp_runtime.call_tool', return_value={'success': True, 'data': {}}):
            result = mcp_assistant.process(login_user(), '查询库存并列出未处理预警')

        self.assertTrue(result['success'])
        self.assertEqual(result['message'], '库存和未处理预警均已查询。')
        self.assertEqual(client.tool_completion.call_count, 4)

    def test_parallel_read_only_calls_from_local_model_are_serialized(self):
        """Ollama may emit two read calls despite parallel_tool_calls=false."""
        from apps.ai.services.mcp_assistant import mcp_assistant

        client = MagicMock()
        client.tool_completion.side_effect = [
            {'tool_calls': [
                {'id': 'inventory', 'type': 'function', 'function': {
                    'name': 'business_query',
                    'arguments': '{"resource":"inventory","operation":"list","filters":{}}',
                }},
                {'id': 'alert', 'type': 'function', 'function': {
                    'name': 'business_query',
                    'arguments': '{"resource":"alert","operation":"list","filters":{"status":"unprocessed"}}',
                }},
            ]},
            {'content': '库存和未处理预警均已查询。'},
        ]
        tools = [{'name': 'business_query', 'description': '', 'inputSchema': {
            'type': 'object', 'properties': {'resource': {'type': 'string', 'enum': ['inventory', 'alert']}},
            'required': ['resource'], 'additionalProperties': False,
        }}]

        def execute(_user, _name, arguments):
            return {'success': True, 'data': {'items': [arguments['resource']]}}

        with patch('apps.ai.services.mcp_assistant.AIModelConfig.get_latest_chat_runtime_config', return_value={'model_name': 'qwen3.8:27b'}), \
                patch('apps.ai.services.mcp_assistant.AIClient.from_config', return_value=client), \
                patch('apps.ai.services.mcp_runtime.project_mcp_runtime.list_tools', return_value=tools), \
                patch('apps.ai.services.mcp_runtime.project_mcp_runtime.call_tool', side_effect=execute) as call:
            result = mcp_assistant.process(login_user(), '查询库存并列出未处理预警')

        self.assertTrue(result['success'])
        self.assertEqual([item[0][2]['resource'] for item in call.call_args_list], ['inventory', 'alert'])
        self.assertEqual(client.tool_completion.call_count, 2)

    def test_compound_writes_are_grouped_for_one_explicit_confirmation(self):
        from apps.ai.services.mcp_assistant import mcp_assistant

        client = MagicMock()
        client.tool_completion.side_effect = [{'tool_calls': [
            {'id': 'write-1', 'type': 'function', 'function': {
                'name': 'business_prepare', 'arguments': json.dumps({
                    'resource': 'personal_note', 'operation': 'create',
                    'changes': {'title': '整理客户资料'},
                }),
            }},
            {'id': 'write-2', 'type': 'function', 'function': {
                'name': 'business_prepare', 'arguments': json.dumps({
                    'resource': 'personal_task', 'operation': 'create',
                    'changes': {'title': '安排客户回访'},
                }),
            }},
        ]}, {'content': '两项操作都已准备，等待确认。'}]
        preview = {
            'success': True, 'requires_confirmation': True,
            'action_plan': {'resource': 'personal_note', 'operation': 'create',
                            'object_ids': [], 'changes': {'title': '整理客户资料'}, 'context': {}},
            'change_set': [{'app_label': 'personal', 'model_name': 'PersonalNote',
                            'object_pk': 'NEW', 'after_snapshot': {'title': '整理客户资料'}}],
            'task': {'title': '新增笔记'}, 'components': [],
        }
        batch_result = {'success': True, 'requires_confirmation': True,
                        'action_plan': {'resource': 'batch'},
                        'task': {'batch_items': [{'key': '1'}, {'key': '2'}]}}
        with patch('apps.ai.services.mcp_assistant.AIModelConfig.get_latest_chat_runtime_config', return_value={'model_name': 'test-model'}), \
                patch('apps.ai.services.mcp_assistant.AIClient.from_config', return_value=client), \
                patch('apps.ai.services.mcp_runtime.project_mcp_runtime.list_tools', return_value=[]), \
                patch('apps.ai.services.mcp_runtime.project_mcp_runtime.call_tool',
                      side_effect=[preview, {**preview, 'action_plan': {**preview['action_plan'], 'resource': 'personal_task'},
                                             'change_set': [{**preview['change_set'][0], 'model_name': 'PersonalTask',
                                                             'after_snapshot': {'title': '安排客户回访'}}]}]) as call, \
                patch('apps.ai.services.batch_operations.prepare_batch', return_value=batch_result) as prepare:
            result = mcp_assistant.process(login_user(), '新建客户资料笔记，并创建客户回访任务')

        self.assertTrue(result['success'], result)
        self.assertTrue(result['requires_confirmation'])
        self.assertEqual(result['action_plan']['resource'], 'batch')
        self.assertEqual(len(result['task']['batch_items']), 2)
        self.assertEqual(call.call_count, 2)
        self.assertEqual(len(prepare.call_args.args[2]), 2)
        self.assertEqual(client.tool_completion.call_count, 2)

    def test_missing_explicit_read_resource_is_recovered_with_schema_safe_filters(self):
        from apps.ai.services.mcp_assistant import mcp_assistant

        client = MagicMock()
        client.tool_completion.side_effect = [
            {'tool_calls': [{'id': 'inventory', 'type': 'function', 'function': {
                'name': 'business_query',
                'arguments': '{"resource":"inventory","operation":"list"}',
            }}]},
            {'content': '库存已查询。'},
            {'content': '库存已再次查询。'},
            {'content': '库存和未处理预警均已查询。'},
        ]
        tools = [{'name': 'business_query', 'description': '', 'inputSchema': {
            'type': 'object', 'properties': {'resource': {'type': 'string', 'enum': ['inventory', 'alert']}},
            'required': ['resource'], 'additionalProperties': False,
        }}]

        def execute(_user, _name, arguments):
            return {'success': True, 'data': {'items': [arguments['resource']]}}

        with patch('apps.ai.services.mcp_assistant.AIModelConfig.get_latest_chat_runtime_config', return_value={'model_name': 'qwen3.8:27b'}), \
                patch('apps.ai.services.mcp_assistant.AIClient.from_config', return_value=client), \
                patch('apps.ai.services.mcp_runtime.project_mcp_runtime.list_tools', return_value=tools), \
                patch('apps.ai.services.mcp_runtime.project_mcp_runtime.query_schema', return_value={
                    'filters': {'properties': {'status': {}}},
                }), \
                patch('apps.ai.services.mcp_runtime.project_mcp_runtime.call_tool', side_effect=execute) as call:
            result = mcp_assistant.process(login_user(), '查询库存并列出未处理预警')

        self.assertTrue(result['success'])
        arguments = [item[0][2] for item in call.call_args_list]
        self.assertEqual(arguments[-1], {'resource': 'alert', 'operation': 'list', 'filters': {'status': 'pending'}})

    def test_empty_query_result_drops_unexecuted_fallback_advice(self):
        from apps.ai.services.mcp_assistant import mcp_assistant

        client = MagicMock()
        client.tool_completion.side_effect = [
            {'tool_calls': [{'id': 'empty', 'type': 'function', 'function': {
                'name': 'business_query', 'arguments': '{"resource":"customer","operation":"list"}'}}]},
            {'content': '暂无客户记录。建议检查权限或调整筛选条件，是否需要继续？'},
        ]
        tools = [{'name': 'business_query', 'description': '', 'inputSchema': {
            'type': 'object', 'properties': {'resource': {'type': 'string', 'enum': ['customer']}},
            'required': ['resource'], 'additionalProperties': False,
        }}]
        with patch('apps.ai.services.mcp_assistant.AIModelConfig.get_latest_chat_runtime_config', return_value={'model_name': 'test-model'}), \
                patch('apps.ai.services.mcp_assistant.AIClient.from_config', return_value=client), \
                patch('apps.ai.services.mcp_runtime.project_mcp_runtime.list_tools', return_value=tools), \
                patch('apps.ai.services.mcp_runtime.project_mcp_runtime.call_tool', return_value={
                    'success': True, 'data': {'items': [], 'total': 0}, 'result': '当前没有客户记录。'}):
            result = mcp_assistant.process(login_user(), '查询客户')

        self.assertEqual(result['message'], '当前没有客户记录。')

    def test_malformed_tool_arguments_are_rejected_before_business_call(self):
        from apps.ai.services.mcp_assistant import mcp_assistant

        client = MagicMock()
        client.tool_completion.return_value = {
            'tool_calls': [{'id': 'call-invalid', 'type': 'function', 'function': {
                'name': 'business_query', 'arguments': '{not-json',
            }}],
        }
        with patch('apps.ai.services.mcp_assistant.AIModelConfig.get_latest_chat_runtime_config', return_value={'model_name': 'test-model'}), \
                patch('apps.ai.services.mcp_assistant.AIClient.from_config', return_value=client), \
                patch('apps.ai.services.mcp_runtime.project_mcp_runtime.list_tools', return_value=[]), \
                patch('apps.ai.services.mcp_runtime.project_mcp_runtime.call_tool') as call:
            result = mcp_assistant.process(login_user(), '查询客户')

        self.assertFalse(result['success'])
        self.assertIn('无效工具参数', result['message'])
        call.assert_not_called()

    def test_malformed_tool_arguments_get_one_protocol_correction_attempt(self):
        from apps.ai.services.mcp_assistant import mcp_assistant

        client = MagicMock()
        client.tool_completion.side_effect = [
            {'tool_calls': [{'id': 'call-invalid', 'type': 'function', 'function': {
                'name': 'business_query', 'arguments': 'resource=inventory',
            }}]},
            {'tool_calls': [{'id': 'call-fixed', 'type': 'function', 'function': {
                'name': 'business_query',
                'arguments': '{"resource":"inventory","operation":"list"}',
            }}]},
            {'content': '库存查询完成。'},
        ]
        tools = [{'name': 'business_query', 'description': '', 'inputSchema': {
            'type': 'object', 'properties': {'resource': {'type': 'string', 'enum': ['inventory']}},
            'required': ['resource'], 'additionalProperties': False,
        }}]
        with patch('apps.ai.services.mcp_assistant.AIModelConfig.get_latest_chat_runtime_config', return_value={'model_name': 'test-model'}), \
                patch('apps.ai.services.mcp_assistant.AIClient.from_config', return_value=client), \
                patch('apps.ai.services.mcp_runtime.project_mcp_runtime.list_tools', return_value=tools), \
                patch('apps.ai.services.mcp_runtime.project_mcp_runtime.call_tool', return_value={'success': True, 'data': {}}) as call:
            result = mcp_assistant.process(login_user(), '查询库存')

        self.assertTrue(result['success'])
        self.assertEqual(call.call_count, 1)
        self.assertEqual(call.call_args.args[2], {'resource': 'inventory', 'operation': 'list'})
        self.assertEqual(client.tool_completion.call_count, 3)

    def test_native_object_arguments_are_accepted_and_passed_as_a_dict(self):
        from apps.ai.services.mcp_assistant import mcp_assistant

        client = MagicMock()
        client.tool_completion.side_effect = [
            {'tool_calls': [{'id': 'call-object', 'type': 'function', 'function': {
                'name': 'native_operation_schema', 'arguments': {'operation_name': 'inventory.warehouse.list'},
            }}]},
            {'content': '仓库列表已准备好'},
        ]
        with patch('apps.ai.services.mcp_assistant.AIModelConfig.get_latest_chat_runtime_config', return_value={'model_name': 'test-model'}), \
                patch('apps.ai.services.mcp_assistant.AIClient.from_config', return_value=client), \
                patch('apps.ai.services.mcp_runtime.project_mcp_runtime.list_tools', return_value=[]), \
                patch('apps.ai.services.mcp_runtime.project_mcp_runtime.call_tool', return_value={'success': True, 'input_schema': {}}) as call:
            result = mcp_assistant.process(login_user(), '查看仓库字段')

        self.assertTrue(result['success'])
        self.assertEqual(call.call_args.args[2], {'operation_name': 'inventory.warehouse.list'})

    def test_tool_call_without_id_is_rejected_before_business_call(self):
        from apps.ai.services.mcp_assistant import mcp_assistant

        client = MagicMock()
        client.tool_completion.return_value = {
            'tool_calls': [{'type': 'function', 'function': {
                'name': 'project_capabilities', 'arguments': '{}',
            }}],
        }
        with patch('apps.ai.services.mcp_assistant.AIModelConfig.get_latest_chat_runtime_config', return_value={'model_name': 'test-model'}), \
                patch('apps.ai.services.mcp_assistant.AIClient.from_config', return_value=client), \
                patch('apps.ai.services.mcp_runtime.project_mcp_runtime.list_tools', return_value=[]), \
                patch('apps.ai.services.mcp_runtime.project_mcp_runtime.call_tool') as call:
            result = mcp_assistant.process(login_user(), '列出能力')

        self.assertFalse(result['success'])
        self.assertIn('无效工具调用', result['message'])
        call.assert_not_called()

    def test_unavailable_native_batch_candidate_returns_tool_error_and_recovers(self):
        from apps.ai.services.mcp_assistant import mcp_assistant

        user = login_user()
        client = MagicMock()
        client.tool_completion.side_effect = [
            {'tool_calls': [{'id': 'unsupported', 'type': 'function', 'function': {
                'name': 'native_operation', 'arguments': {
                    'operation_name': 'disk.file.permanent_delete', 'arguments': {},
                },
            }}]},
            {'tool_calls': [{'id': 'preview', 'type': 'function', 'function': {
                'name': 'business_batch_prepare', 'arguments': {
                    'resource': 'disk', 'operation': 'delete', 'filters': {},
                },
            }}]},
        ]
        preview = {'success': True, 'requires_confirmation': True,
                   'action_plan': {'resource': 'batch'}, 'message': 'Preview ready'}
        with patch('apps.ai.services.mcp_assistant.AIModelConfig.get_latest_chat_runtime_config',
                   return_value={'model_name': 'test-model'}), \
                patch('apps.ai.services.mcp_assistant.AIClient.from_config', return_value=client), \
                patch('apps.ai.services.mcp_runtime.project_mcp_runtime.list_tools', return_value=[]), \
                patch('apps.ai.services.mcp_runtime.project_mcp_runtime.call_tool', return_value=preview) as call:
            result = mcp_assistant.process(user, '\u5220\u9664\u7f51\u76d8\u4e2d\u6240\u6709\u6587\u4ef6')

        self.assertTrue(result.get('requires_confirmation'), result)
        self.assertEqual(client.tool_completion.call_count, 2)
        error = next(item for item in client.tool_completion.call_args_list[1].args[0]
                     if item.get('tool_call_id') == 'unsupported')
        self.assertEqual(error['role'], 'tool')
        self.assertEqual(error['tool_call_id'], 'unsupported')
        self.assertFalse(json.loads(error['content'])['success'])
        call.assert_called_once_with(user, 'business_batch_prepare', {
            'resource': 'disk', 'operation': 'delete', 'filters': {},
        })


class MCPDatabaseTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username='mcp-user', password='test-password')
        self.other = get_user_model().objects.create_user(username='mcp-other', password='test-password')

    def prepare_note(self):
        with patch('apps.ai.services.mcp_runtime.module_enabled', return_value=True):
            return ProjectMCPRuntime().call_tool(self.user, 'business_prepare', {
                'resource': 'personal_note', 'operation': 'create',
                'changes': {'title': '确认后保存', 'content': '真实正文'},
            })

    def test_finance_payment_uses_native_validation_and_bank_ledger(self):
        from decimal import Decimal
        from apps.ai.services.operation_service import operation_service
        from apps.finance.models import BankTransaction, FinanceAccount, Payment
        from apps.project.models import Project

        project = Project.objects.create(name='付款关联项目', code='MCP-PAY', creator=self.user)
        account = FinanceAccount.objects.create(name='付款账户', current_balance=Decimal('100'))
        args = {'resource': 'payment', 'operation': 'create', 'changes': {
            'project_id': project.pk, 'account_id': account.pk,
            'amount': 12.5, 'payment_date': '2026-11-16T10:00:00+08:00',
        }}
        with patch.object(self.user, 'has_perm', return_value=True), patch('apps.ai.services.mcp_runtime.module_enabled', return_value=True):
            payload = ProjectMCPRuntime().call_tool(self.user, 'business_prepare', args)
            self.assertTrue(payload.get('requires_confirmation'), payload)
            self.assertEqual(Payment.objects.count(), 0)
            self.assertEqual(BankTransaction.objects.count(), 0)
            operation = operation_service.create_preview_operation(self.user, None, None, None, payload)
            result = operation_service.confirm_operation(operation.id, operation.confirmation_token, self.user)
            self.assertTrue(result['success'], result)
            account.refresh_from_db()
            self.assertEqual(account.current_balance, Decimal('87.50'))
            self.assertEqual(BankTransaction.objects.get().related_id, Payment.objects.get().pk)
            args['changes']['amount'] = -1
            self.assertFalse(ProjectMCPRuntime().call_tool(self.user, 'business_prepare', args)['success'])
            self.assertEqual(Payment.objects.count(), 1)

    def test_real_preview_confirm_and_replay_are_isolated_and_audited(self):
        from apps.ai.models import AIOperation
        from apps.ai.services.operation_service import operation_service
        from apps.personal.models import PersonalNote
        from apps.ai.services.rollback_service import rollback_service

        payload = self.prepare_note()
        self.assertTrue(payload['requires_confirmation'])
        rows = payload['components'][0]['rows']
        self.assertIn({'record': '新增', 'field': '笔记标题', 'before': '未设置', 'after': '确认后保存'}, rows)
        self.assertIn('是', [row['after'] for row in rows])
        self.assertNotIn('user_id', [row['field'] for row in rows])
        self.assertEqual(PersonalNote.objects.count(), 0)
        operation = operation_service.create_preview_operation(self.user, None, None, None, payload)
        with self.assertRaises(AIOperation.DoesNotExist):
            operation_service.confirm_operation(operation.id, operation.confirmation_token, self.other)
        with patch('apps.ai.services.mcp_runtime.module_enabled', return_value=True):
            result = operation_service.confirm_operation(operation.id, operation.confirmation_token, self.user)
            self.assertTrue(result['success'], result)
            self.assertFalse(operation_service.confirm_operation(operation.id, operation.confirmation_token, self.user)['success'])
        note = PersonalNote.objects.get()
        self.assertEqual(note.user_id, self.user.pk)
        self.assertEqual(note.content, '真实正文')
        operation.refresh_from_db()
        self.assertEqual(operation.status, 'executed')
        self.assertEqual(operation.change_sets.count(), 1)
        self.assertFalse(operation.change_sets.get().is_rollback_supported)
        self.assertFalse(rollback_service.rollback_operation(operation.id, self.user)['success'])

    def test_changed_record_requires_a_new_preview_before_update_or_delete(self):
        from apps.ai.services.operation_service import operation_service
        from apps.personal.models import PersonalNote

        for action in ('update', 'delete'):
            with self.subTest(action=action):
                note = PersonalNote.objects.create(user=self.user, title='预览时的标题', content='正文')
                with patch('apps.ai.services.mcp_runtime.module_enabled', return_value=True):
                    payload = ProjectMCPRuntime().call_tool(self.user, 'business_prepare', {
                        'resource': 'personal_note', 'operation': action, 'object_ids': [note.pk],
                        'changes': {'title': 'AI修改'} if action == 'update' else {},
                    })
                    operation = operation_service.create_preview_operation(self.user, None, None, None, payload)
                    PersonalNote.objects.filter(pk=note.pk).update(content='其他用户随后修改的正文')
                    result = operation_service.confirm_operation(operation.pk, operation.confirmation_token, self.user)
                self.assertFalse(result['success'], result)
                self.assertIn('重新', result['message'])
                note.refresh_from_db()
                self.assertEqual(note.title, '预览时的标题')
                self.assertEqual(note.content, '其他用户随后修改的正文')
                self.assertEqual(operation.change_sets.count(), 0)

    def test_unchanged_record_can_be_confirmed_with_a_version_check(self):
        from apps.ai.services.operation_service import operation_service
        from apps.personal.models import PersonalNote

        note = PersonalNote.objects.create(user=self.user, title='原标题', content='正文')
        with patch('apps.ai.services.mcp_runtime.module_enabled', return_value=True):
            payload = ProjectMCPRuntime().call_tool(self.user, 'business_prepare', {
                'resource': 'personal_note', 'operation': 'update', 'object_ids': [note.pk],
                'changes': {'title': '新标题'},
            })
            operation = operation_service.create_preview_operation(self.user, None, None, None, payload)
            result = operation_service.confirm_operation(operation.pk, operation.confirmation_token, self.user)
        self.assertTrue(result['success'], result)
        note.refresh_from_db()
        self.assertEqual(note.title, '新标题')

    def test_partial_adapter_write_is_rolled_back_on_failure_or_exception(self):
        from apps.ai.services.operation_service import operation_service
        from apps.personal.models import PersonalNote

        def partial_write(*_args, **_kwargs):
            PersonalNote.objects.create(user=self.user, title='不能留下的部分写入', content='正文')
            if raises:
                raise ValueError('adapter failed')
            return {'success': False, 'message': '业务校验失败'}

        for raises in (False, True):
            with self.subTest(raises=raises):
                operation = operation_service.create_preview_operation(self.user, None, None, None, self.prepare_note())
                with patch('apps.ai.services.mcp_runtime.module_enabled', return_value=True), \
                        patch('apps.ai.services.operation_service.AIActionGateway.execute_confirmed_action', side_effect=partial_write):
                    result = operation_service.confirm_operation(operation.id, operation.confirmation_token, self.user)
                self.assertFalse(result['success'])
                self.assertEqual(PersonalNote.objects.count(), 0)
                operation.refresh_from_db()
                self.assertEqual(operation.status, 'failed')
                self.assertTrue(operation.confirmation.is_used)

    def test_chat_enrichment_preserves_exact_action_and_confirmation_controls(self):
        from apps.ai.views import AIChatStreamView
        from apps.ai.models import AIOperation

        payload = self.prepare_note()
        plan = dict(payload['action_plan'])
        with patch.object(AIChatStreamView, 'save_chat_record', return_value=(None, None, None)), \
                patch('apps.ai.services.confirmation_service.confirmation_service.build_confirmation_payload') as legacy:
            result = AIChatStreamView()._enrich_intent_payload(self.user, None, '记录笔记', payload)
        legacy.assert_not_called()
        self.assertEqual(result['action_plan'], plan)
        self.assertEqual(AIOperation.objects.get(pk=result['operation_id']).preview_payload, plan)
        self.assertEqual(result['task']['execution_mode'], 'mcp_preview')
        self.assertIn('confirm_operation', [option['action'] for option in result['options']])
        self.assertIn('cancel', [option['action'] for option in result['options']])

    def test_project_confirm_rechecks_permission_and_validates_values(self):
        from apps.ai.services.action_contracts import AIActionRequest
        from apps.ai.services.module_adapters.project import ProjectModuleAdapter
        from apps.ai.services.operation_service import operation_service
        from apps.project.models import Project

        project = Project.objects.create(name='有权项目', code='MCP-OWNED', creator=self.user)
        adapter = ProjectModuleAdapter()
        for changes in [{'progress': 101}, {'status': 999}, {'start_date': '2026-02-30'}, {'budget': 'NaN'}]:
            with self.subTest(changes=changes), patch.object(self.user, 'has_perm', return_value=True):
                result = adapter.preview(AIActionRequest('project', 'update', [project.pk], changes=changes), self.user)
                self.assertFalse(result['success'])
        with patch.object(self.user, 'has_perm', return_value=True), patch('apps.ai.services.mcp_runtime.module_enabled', return_value=True):
            payload = ProjectMCPRuntime().call_tool(self.user, 'business_prepare', {
                'resource': 'project', 'operation': 'update', 'object_ids': [project.pk], 'changes': {'progress': 80},
            })
        operation = operation_service.create_preview_operation(self.user, None, None, None, payload)
        with patch('apps.ai.services.mcp_runtime.module_enabled', return_value=True):
            self.assertFalse(operation_service.confirm_operation(operation.id, operation.confirmation_token, self.user)['success'])
        project.refresh_from_db()
        self.assertEqual(project.progress, 0)

    def test_expired_and_repeated_confirmations_never_execute(self):
        from apps.ai.services.operation_service import operation_service

        payload = {'action_plan': {'resource': 'personal_note', 'operation': 'create', 'changes': {'title': '记录', 'content': '内容'}},
                   'confirmation': {'required': True}}
        operation = operation_service.create_preview_operation(self.user, None, None, None, payload)
        confirmation = operation.confirmation
        confirmation.expires_at = timezone.now() - timedelta(seconds=1)
        confirmation.save()
        with patch('apps.ai.services.operation_service.AIActionGateway') as gateway:
            self.assertFalse(operation_service.confirm_operation(operation.id, confirmation.token, self.user)['success'])
            gateway.assert_not_called()
        confirmation.expires_at = timezone.now() + timedelta(minutes=1)
        confirmation.save()
        with patch('apps.ai.services.operation_service.AIActionGateway') as gateway:
            gateway.return_value.execute_confirmed_action.return_value = {'success': True}
            self.assertTrue(operation_service.confirm_operation(operation.id, confirmation.token, self.user)['success'])
            self.assertFalse(operation_service.confirm_operation(operation.id, confirmation.token, self.user)['success'])
            self.assertEqual(gateway.return_value.execute_confirmed_action.call_count, 1)

    def test_private_note_scope_and_pagination(self):
        from apps.personal.models import PersonalNote
        from apps.ai.services.query_service import query_service

        for index in range(8):
            PersonalNote.objects.create(user=self.user, title=f'记录{index}', content='正文')
        PersonalNote.objects.create(user=self.other, title='其他用户私有记录', content='私密')
        result = query_service.execute_query('personal_note_list', {'page': 2, 'page_size': 3}, self.user)
        self.assertEqual(result['total'], 8)
        self.assertEqual(len(result['items']), 3)
        self.assertEqual(result['next_page'], 3)
        self.assertNotIn('其他用户私有记录', [item['title'] for item in result['items']])

    def test_project_adapter_denies_missing_permission_and_out_of_scope_record(self):
        from apps.ai.services.action_contracts import AIActionRequest
        from apps.ai.services.module_adapters.project import ProjectModuleAdapter
        from apps.project.models import Project

        adapter = ProjectModuleAdapter()
        project = Project.objects.create(name='私有项目', code='MCP-PRIVATE', creator=self.other)
        action = AIActionRequest(resource='project', operation='update', object_ids=[project.pk], changes={'name': '越权修改'})
        self.assertFalse(adapter.preview(action, self.user)['success'])
        with patch.object(self.user, 'has_perm', return_value=True), self.assertRaises(Project.DoesNotExist):
            adapter.preview(action, self.user)

    @override_settings(MIDDLEWARE=[
        'django.contrib.sessions.middleware.SessionMiddleware',
        'django.contrib.auth.middleware.AuthenticationMiddleware',
        'django.middleware.csrf.CsrfViewMiddleware',
    ])
    def test_mcp_http_keeps_login_and_csrf_protection(self):
        client = Client(enforce_csrf_checks=True)
        url = reverse('ai:mcp_tools')
        self.assertIn(client.post(url, '{}', content_type='application/json').status_code, {302, 403})
        client.force_login(self.user)
        self.assertEqual(client.post(url, '{}', content_type='application/json').status_code, 403)
