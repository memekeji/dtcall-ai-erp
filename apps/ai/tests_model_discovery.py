import json
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from django.test import RequestFactory, SimpleTestCase, TestCase


class ModelDiscoveryTests(SimpleTestCase):
    def test_history_does_not_show_confirm_for_executed_operation(self):
        from apps.ai.views import AIChatDetailView
        from django.utils import timezone

        view = AIChatDetailView()
        view.message_operations = {3: SimpleNamespace(status='executed', id=19)}
        message = SimpleNamespace(id=3, role='assistant', content='请核对', created_at=timezone.now(),
            runtime_payload={'action': 'create', 'intent_type': 'DATA_CREATE', 'requires_confirmation': True,
                'task': {'type': 'business_handoff', 'operation_id': 19, 'confirmation_token': 'token',
                         'action': 'create'},
                'options': [{'action': 'confirm_operation'}], 'confirmation': {'required': True}})
        data = view._serialize_message(message)
        self.assertEqual(data['task']['execution_status'], 'executed')
        self.assertEqual(data['options'], [])
        self.assertNotIn('confirmation_token', data['task'])

    def test_discovery_uses_submitted_credentials(self):
        from apps.ai.views import AIModelDiscoveryView

        request = RequestFactory().post('/ai/model-config/discover-models/', {
            'api_base': 'https://proxy.example.com', 'api_key': 'sk-temporary',
        })
        request.user = SimpleNamespace(is_authenticated=True, has_perm=lambda permission: True)
        client = MagicMock()
        client.list_models.return_value = ['chat-a', 'chat-b']
        with patch('apps.ai.views.AIClient.from_config', return_value=client) as create:
            response = AIModelDiscoveryView.as_view()(request)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(json.loads(response.content)['models'], ['chat-a', 'chat-b'])
        self.assertEqual(create.call_args.args[0]['api_base'], 'https://proxy.example.com/v1')
        self.assertEqual(create.call_args.args[0]['api_key'], 'sk-temporary')

    def test_client_deduplicates_model_ids(self):
        from apps.ai.utils.ai_client import OpenAIClient

        client = OpenAIClient(base_url='https://proxy.example.com', api_key='test')
        response = SimpleNamespace(json=lambda: {'data': [{'id': 'a'}, {'id': 'b'}, {'id': 'a'}]})
        with patch.object(client, '_make_request', return_value=response) as request:
            self.assertEqual(client.list_models(), ['a', 'b'])
        self.assertEqual(request.call_args.args[:2], ('GET', 'https://proxy.example.com/v1/models'))

    def test_tool_request_adapts_explicitly_rejected_optional_parameter(self):
        from apps.ai.utils.ai_client import AIClientError, OpenAIClient

        client = OpenAIClient(base_url='https://proxy.example.com', api_key='test', model_config={'chat': 'chat-model'})
        sent = []
        def request(method, url, **kwargs):
            sent.append(dict(kwargs['json']))
            if len(sent) == 1:
                raise AIClientError('bad request', status_code=400,
                                    detail="Unsupported parameter: 'parallel_tool_calls'")
            return SimpleNamespace(json=lambda: {'choices': [{'finish_reason': 'stop', 'message': {'content': 'ok'}}]})
        with patch.object(client, '_make_request', side_effect=request):
            self.assertEqual(client.tool_completion([{'role': 'user', 'content': 'hello'}], [])['content'], 'ok')
        self.assertNotIn('parallel_tool_calls', sent[1])
        self.assertEqual(sent[1]['model'], 'chat-model')
        self.assertIn('tools', sent[1])

    def test_ollama_uses_native_tool_api_and_disables_thinking(self):
        from apps.ai.utils.ai_client import OpenAIClient

        client = OpenAIClient(base_url='http://127.0.0.1:11434/v1', model_config={'chat': 'qwen3:8b'})
        response = SimpleNamespace(json=lambda: {'message': {'content': '', 'tool_calls': [{
            'function': {'name': 'business_query', 'arguments': {'resource': 'order'}},
        }]}})
        with patch.object(client, '_make_request', return_value=response) as request:
            result = client.tool_completion([{'role': 'user', 'content': 'query'}], [{'type': 'function'}])
        self.assertEqual(request.call_args.args[:2], ('POST', 'http://127.0.0.1:11434/api/chat'))
        self.assertFalse(request.call_args.kwargs['json']['think'])
        self.assertEqual(result['tool_calls'][0]['function']['arguments'], {'resource': 'order'})

    def test_ollama_continuation_converts_arguments_without_changing_history(self):
        from apps.ai.utils.ai_client import OpenAIClient

        client = OpenAIClient(base_url='http://localhost:11434/v1', model_config={'chat': 'qwen3:8b'})
        messages = [
            {'role': 'assistant', 'content': '', 'tool_calls': [{'id': 'first', 'type': 'function',
                'function': {'name': 'business_action_schema', 'arguments': '{"resource":"personal_note","operation":"create"}'}}]},
            {'role': 'tool', 'tool_call_id': 'first', 'content': '{"success":true}'},
        ]
        response = SimpleNamespace(json=lambda: {'message': {'content': 'ready'}})
        with patch.object(client, '_make_request', return_value=response) as request:
            self.assertEqual(client.tool_completion(messages, [])['content'], 'ready')
        sent = request.call_args.kwargs['json']['messages']
        self.assertIsInstance(sent[0]['tool_calls'][0]['function']['arguments'], dict)
        self.assertEqual(sent[1]['tool_name'], 'business_action_schema')
        self.assertIsInstance(messages[0]['tool_calls'][0]['function']['arguments'], str)
        self.assertEqual(messages[1]['tool_call_id'], 'first')

    def test_compact_tools_keep_native_execution_permission_validation(self):
        from apps.ai.services.mcp_runtime import ProjectMCPRuntime

        runtime = ProjectMCPRuntime()
        user = SimpleNamespace(is_authenticated=True, is_active=True, status=1)
        capabilities = [{'resource': 'native:customer.detail', 'intent_mode': 'query'}]
        with patch.object(runtime, 'capabilities', return_value=capabilities):
            compact = runtime.list_tools(user, compact=True)
            full = runtime.list_tools(user)
            for name in ('native_operation', 'native_operation_schema'):
                tool = next(item for item in compact if item['name'] == name)
                self.assertNotIn('enum', tool['inputSchema']['properties']['operation_name'])
                tool = next(item for item in full if item['name'] == name)
                self.assertEqual(tool['inputSchema']['properties']['operation_name']['enum'], ['customer.detail'])
            with self.assertRaises(ValueError):
                runtime.call_tool(user, 'native_operation', {'operation_name': 'system.unregistered', 'arguments': {}})

    def test_discovery_requires_configuration_permission(self):
        from apps.ai.views import AIModelDiscoveryView

        request = RequestFactory().post('/ai/model-config/discover-models/', {'api_base': 'https://proxy.example.com'})
        request.user = SimpleNamespace(is_authenticated=True, has_perm=lambda permission: False)
        with patch('apps.ai.views.AIClient.from_config') as create:
            self.assertEqual(AIModelDiscoveryView.as_view()(request).status_code, 403)
        create.assert_not_called()

    def test_confirmation_without_preview_is_not_sent_to_model(self):
        from apps.ai.views import AIChatStreamView

        with patch('apps.ai.views.operation_service.get_latest_preview_operation', return_value=None):
            payload = AIChatStreamView()._build_pending_operation_follow_up_payload(
                SimpleNamespace(id=9), 3, '确认')
        self.assertFalse(payload['success'])
        self.assertIn('没有待确认的操作', payload['message'])

    def test_read_only_clarification_cannot_create_write_confirmation(self):
        from apps.ai.services.confirmation_service import confirmation_service

        payload = confirmation_service.build_confirmation_payload({
            'action': 'list', 'data_type': 'order', 'requires_confirmation': True,
        })
        self.assertEqual(payload, {})

    def test_configured_model_failure_keeps_configuration_metadata(self):
        from apps.ai.services.mcp_assistant import mcp_assistant
        from apps.ai.services.enhanced_intent_service import enhanced_intent_service
        from apps.ai.utils.ai_client import AIClientError

        client = MagicMock()
        client.tool_completion.side_effect = AIClientError('failure', status_code=401, error_code='http_error')
        user = SimpleNamespace(is_authenticated=True, is_active=True, status=1, is_superuser=True,
                               has_perm=lambda _permission: True)
        with patch('apps.ai.models.AIModelConfig.get_latest_chat_runtime_config', return_value={
                'model_name': 'selected', 'provider': 'openai'}), \
                patch('apps.ai.services.mcp_assistant.AIClient.from_config', return_value=client), \
                patch('apps.ai.services.mcp_assistant.project_mcp_runtime.list_tools', return_value=[]):
            payload = mcp_assistant.process(user, '你好')
        self.assertFalse(payload['success'])
        self.assertTrue(payload['ai_configured'])
        self.assertEqual(payload['model_name'], 'selected')
        self.assertIn('401', payload['message'])
        meta = enhanced_intent_service._build_recognition_meta(payload)
        self.assertEqual(meta['status_label'], '模型不可用')
        self.assertEqual(meta['source_label'], '调用失败')

    def test_mutating_request_does_not_finish_as_query_only(self):
        from apps.ai.services.mcp_assistant import mcp_assistant

        client = MagicMock()
        client.tool_completion.side_effect = [
            {'content': '已查到订单。'},
            {'tool_calls': [{'id': 'preview', 'function': {'name': 'business_prepare',
                'arguments': '{"resource":"order","operation":"update","object_ids":[1],"changes":{"remark":"test"}}'}}]},
        ]
        preview = {'success': True, 'requires_confirmation': True, 'action_plan': {'operation': 'update'}}
        user = SimpleNamespace(is_authenticated=True, is_active=True, status=1, is_superuser=True,
                               has_perm=lambda _permission: True)
        with patch('apps.ai.models.AIModelConfig.get_latest_chat_runtime_config', return_value={'model_name': 'selected'}), \
                patch('apps.ai.services.mcp_assistant.AIClient.from_config', return_value=client), \
                patch('apps.ai.services.mcp_assistant.project_mcp_runtime.list_tools', return_value=[]), \
                patch('apps.ai.services.mcp_assistant.project_mcp_runtime.call_tool', return_value=preview):
            payload = mcp_assistant.process(user, '把订单备注改成test')
        self.assertTrue(payload['requires_confirmation'])
        self.assertEqual(client.tool_completion.call_count, 2)

    def test_batch_collection_update_is_rejected_before_preparing_any_write(self):
        from apps.ai.services.mcp_assistant import mcp_assistant
        from apps.ai.services.enhanced_intent_service import enhanced_intent_service

        user = SimpleNamespace(is_authenticated=True, is_active=True, status=1, is_superuser=True,
                               has_perm=lambda _permission: True)
        client = MagicMock()
        client.tool_completion.return_value = {'tool_calls': [{'id': 'write', 'type': 'function',
            'function': {'name': 'business_prepare', 'arguments': json.dumps({
                'resource': 'order', 'operation': 'update', 'object_ids': [1],
                'changes': {'finance_status': 'completed'},
            })}}]}
        with patch('apps.ai.models.AIModelConfig.get_latest_chat_runtime_config', return_value={'model_name': 'test'}), \
                patch('apps.ai.services.mcp_assistant.AIClient.from_config', return_value=client), \
                patch('apps.ai.services.mcp_runtime.project_mcp_runtime.list_tools', return_value=[]), \
                patch('apps.ai.services.mcp_runtime.project_mcp_runtime.call_tool') as call:
            result = mcp_assistant.process(user, '把所有订单收款状态改为已完成')
        self.assertIn('success', result, repr(result))
        self.assertFalse(result['success'])
        self.assertIn('批量写入请求', result['message'])
        meta = enhanced_intent_service._build_recognition_meta(result)
        self.assertEqual(meta['source_label'], '操作校验')
        self.assertEqual(meta['status_label'], '模型未调用')
        call.assert_not_called()
        client.tool_completion.assert_not_called()

    def test_collection_queries_require_finance_records_not_fulfillment_status(self):
        from apps.ai.services.mcp_assistant import mcp_assistant

        tools = [{'name': 'business_query', 'inputSchema': {'properties': {
            'resource': {'enum': ['order', 'finance_receivable', 'finance_income']}}}}]
        self.assertEqual(mcp_assistant._required_query_resources(
            '查询所有订单收款状态', tools), {'order', 'finance_receivable', 'finance_income'})


class ChatHistoryOwnershipTests(TestCase):
    def test_history_is_owner_scoped_and_reflects_executed_operation(self):
        from django.contrib.auth import get_user_model
        from django.http import Http404
        from apps.ai.models import AIChat, AIChatMessage, AIOperation
        from apps.ai.views import AIChatDetailView

        owner = get_user_model().objects.create(username='history-owner')
        other = get_user_model().objects.create(username='history-other')
        chat = AIChat.objects.create(user=owner, title='history', session_id='history-test')
        message = AIChatMessage.objects.create(chat=chat, role='assistant', content='preview', runtime_payload={
            'intent_type': 'DATA_CREATE', 'action': 'create',
            'task': {'type': 'business_handoff', 'action': 'create', 'operation_id': 1,
                     'confirmation_token': 'used-token'}, 'options': [{'action': 'confirm_operation'}],
        })
        AIOperation.objects.create(user=owner, chat=chat, ai_message=message, status='executed',
                                   resource_type='personal_note', operation_type='create')
        request = RequestFactory().get(f'/ai/chat/{chat.pk}/', HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        request.user = other
        with self.assertRaises(Http404):
            AIChatDetailView.as_view()(request, pk=chat.pk)
        request.user = owner
        response = AIChatDetailView.as_view()(request, pk=chat.pk)
        data = json.loads(response.content)['messages'][0]
        self.assertEqual(data['task']['execution_status'], 'executed')
        self.assertEqual(data['options'], [])
