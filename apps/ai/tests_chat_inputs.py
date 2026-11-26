import json
from unittest.mock import MagicMock, patch

from django.contrib.auth import get_user_model
from django.test import TestCase, SimpleTestCase, override_settings
from django.urls import reverse

from apps.ai.models import AIChat, AIChatMessage
from apps.ai.services.mcp_runtime import ProjectMCPRuntime


@override_settings(MIDDLEWARE=[
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
])
class ChatInputTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username='input-owner')
        self.other = get_user_model().objects.create_user(username='input-other')
        self.chat = AIChat.objects.create(user=self.user, title='input')
        self.runtime = ProjectMCPRuntime()
        self.module = patch('apps.ai.services.mcp_runtime.module_enabled', return_value=True)
        self.module.start()
        self.addCleanup(self.module.stop)
        self.client.force_login(self.user)

    def draft(self):
        result = self.runtime.call_tool(self.user, 'business_prepare', {
            'resource': 'personal_note', 'operation': 'create', 'changes': {'content': 'known content'},
        })
        self.assertTrue(result['requires_input'], result)
        self.assertFalse(result.get('requires_confirmation'))
        return AIChatMessage.objects.create(chat=self.chat, role='assistant', content=result['message'],
                                            runtime_payload=result)

    def submit(self, message, values):
        return self.client.post(reverse('ai:operation_input'), json.dumps({
            'message_id': message.pk, 'values': values,
        }), content_type='application/json')

    def test_form_submission_prepares_then_confirm_writes_once(self):
        from apps.personal.models import PersonalNote
        from apps.ai.services.operation_service import operation_service

        message = self.draft()
        response = self.submit(message, {'title': 'collected-title'})
        self.assertEqual(response.status_code, 200, response.content)
        payload = response.json()
        self.assertTrue(payload['requires_confirmation'], payload)
        self.assertFalse(PersonalNote.objects.filter(title='collected-title').exists())
        self.assertEqual(self.submit(message, {'title': 'replay'}).status_code, 400)
        result = operation_service.confirm_operation(payload['operation_id'], payload['confirmation']['token'], self.user)
        self.assertTrue(result['success'], result)
        self.assertEqual(PersonalNote.objects.filter(title='collected-title').count(), 1)

    def test_form_owner_field_allowlist_and_required_validation(self):
        message = self.draft()
        self.assertEqual(self.submit(message, {'user_id': self.other.pk, 'title': 'bad'}).status_code, 400)
        self.assertEqual(self.submit(message, {'title': ''}).status_code, 400)
        self.client.force_login(self.other)
        self.assertEqual(self.submit(message, {'title': 'stolen'}).status_code, 404)

    def test_native_missing_data_uses_same_form_contract(self):
        self.user.is_superuser = True
        result = self.runtime.call_tool(self.user, 'native_operation', {
            'operation_name': 'payroll.period_create', 'arguments': {'data': {}},
        })
        self.assertTrue(result['requires_input'], result)
        self.assertIn('data.year', result['task']['input_fields'])

    def test_order_customer_lookup_is_limited_to_visible_records(self):
        from apps.customer.models import Customer
        from apps.ai.services.chat_input import input_form, lookup_options

        visible = Customer.objects.create(name='Visible selection', belong_uid=self.user.pk, delete_time=0)
        Customer.objects.create(name='Hidden selection', belong_uid=self.other.pk, delete_time=0)
        schema = {'type': 'object', 'properties': {'customer_id': {
            'type': 'integer', 'description': '关联客户'}}, 'required': ['customer_id']}
        with patch('apps.ai.services.query_service.query_service.check_permission', return_value=True):
            payload = input_form(self.user, 'business_prepare', {
                'resource': 'order', 'operation': 'create', 'changes': {'amount': 100},
            }, {'amount': 100}, schema, 'changes', '新增订单')
        self.assertTrue(payload['requires_input'], payload)
        with patch('apps.ai.services.query_service.query_service.check_permission', return_value=True):
            values = lookup_options(self.user, payload, 'customer_id', 'selection')
        self.assertEqual(values, [{'value': visible.pk, 'label': visible.name}])

    def custom_form(self):
        form = self.runtime.call_tool(self.user, 'request_input', {
            'title': '订单信息', 'purpose': '继续创建用户要求的订单',
            'fields': [
                {'key': 'product', 'label': '产品名称', 'type': 'text', 'required': True,
                 'initial_value': '云服务'},
                {'key': 'amount', 'label': '金额', 'type': 'number', 'required': True},
                {'key': 'start_time', 'label': '开始时间', 'type': 'time', 'required': True,
                 'initial_value': '09:00'},
                {'key': 'notes', 'label': '补充说明', 'type': 'textarea', 'required': False},
                {'key': 'billing', 'label': '计费周期', 'type': 'select', 'required': True,
                 'options': [{'value': 'month', 'label': '月付'}, {'value': 'year', 'label': '年付'}]},
            ],
        })
        form['input_request']['original_query'] = 'Please create a meeting; collect missing fields and do not write before confirmation.'
        return form

    def test_ai_can_call_a_typed_custom_form_and_optional_values_are_allowed(self):
        from apps.ai.services.chat_input import complete_input

        form = self.custom_form()
        self.assertTrue(form['requires_input'], form)
        self.assertEqual(form['task']['input_fields']['billing']['enum'], ['month', 'year'])
        self.assertEqual(form['task']['input_fields']['notes']['required'], False)
        result = complete_input(self.user, form, {
            'product': '云服务', 'amount': 120.5, 'start_time': '09:00', 'notes': '', 'billing': 'year',
        })
        self.assertTrue(result['resume_with_ai'])
        self.assertIn('120.5', result['resume_prompt'])
        self.assertIn('year', result['resume_prompt'])
        self.assertNotIn('"notes": ""', result['resume_prompt'])

    def test_custom_form_submission_resumes_ai_in_the_same_chat(self):
        from apps.ai.services.mcp_assistant import mcp_assistant

        form = self.custom_form()
        message = AIChatMessage.objects.create(chat=self.chat, role='assistant', content=form['message'],
                                               runtime_payload=form)
        with patch('apps.ai.services.mcp_assistant.mcp_assistant.process', return_value={
            'success': True, 'message': '信息已收到，已生成待确认预览。',
        }) as resume:
            response = self.submit(message, {
            'product': '云服务', 'amount': 120.5, 'start_time': '09:00', 'notes': '', 'billing': 'year',
        })
        self.assertEqual(response.status_code, 200, response.content)
        resume.assert_called_once()
        args, kwargs = resume.call_args
        self.assertEqual(args[0].pk, self.user.pk)
        self.assertEqual(kwargs['chat_id'], self.chat.pk)
        self.assertIn('120.5', args[1])
        self.assertIn('Please create a meeting', resume.call_args.kwargs['intent_query'])
        message.refresh_from_db()
        self.assertFalse(message.runtime_payload['requires_input'])
        self.assertTrue(message.runtime_payload['task']['input_submitted'])

    def test_dynamic_form_rejects_invalid_select_and_date_values(self):
        from apps.ai.services.chat_input import complete_input

        form = self.custom_form()
        with self.assertRaises(ValueError):
            complete_input(self.user, form, {
                'product': '云服务', 'amount': 120.5, 'start_time': '09:00', 'notes': '', 'billing': 'invalid',
            })

    def test_dynamic_form_rejects_repeating_previously_submitted_fields(self):
        from apps.ai.services.chat_input import remove_previously_collected_fields

        prior = self.custom_form()
        prior['task']['input_submitted'] = True
        prior['task']['original_query'] = prior['input_request']['original_query']
        prior['task']['collected_values'] = {
            'product': '云服务', 'amount': 120.5, 'start_time': '09:00', 'notes': '', 'billing': 'year',
        }
        message = AIChatMessage.objects.create(chat=self.chat, role='assistant', content='submitted',
                                               runtime_payload=prior)
        arguments = {'title': '重复表单', 'fields': [
            {'key': 'topic', 'label': '产品名称', 'type': 'text', 'required': True, 'initial_value': '云服务'},
            {'key': 'price', 'label': '金额', 'type': 'number', 'required': True, 'initial_value': 120.5},
        ]}
        result = remove_previously_collected_fields(self.user, self.chat.pk,
                    prior['input_request']['original_query'], arguments)
        self.assertFalse(result['success'])
        self.assertIn('产品名称', result['message'])
        arguments['fields'].append({'key': 'delivery', 'label': '交付日期', 'type': 'date', 'required': True})
        result = remove_previously_collected_fields(self.user, self.chat.pk,
                    prior['input_request']['original_query'], arguments)
        self.assertEqual([field['key'] for field in result['fields']], ['delivery'])
        message.refresh_from_db()

    def test_customer_deal_ranking_uses_server_sum_and_visible_scope(self):
        from datetime import date
        from decimal import Decimal
        from apps.customer.models import Customer, CustomerOrder
        from apps.ai.services.query_service import query_service

        owned = Customer.objects.create(name='Owned', belong_uid=self.user.pk, delete_time=0)
        shared = Customer.objects.create(name='Shared', belong_uid=self.other.pk,
                                         share_ids=str(self.user.pk), delete_time=0)
        Customer.objects.create(name='Hidden', belong_uid=self.other.pk, delete_time=0)
        for customer, number, amount, status in [
            (owned, 'RANK-1', '100.10', 'processing'),
            (owned, 'RANK-2', '10.20', 'cancelled'),
            (shared, 'RANK-3', '200.30', 'pending'),
        ]:
            CustomerOrder.objects.create(customer=customer, order_number=number, product_name='Product',
                amount=amount, order_date=date.today(), status=status, create_user=self.user, delete_time=0)
        result = query_service.customer_deal_ranking(self.user, {})
        self.assertEqual(result['data']['total'], 2)
        self.assertEqual(result['data']['total_amount'], Decimal('310.60'))
        self.assertEqual(result['data']['items'][0]['name'], 'Shared')
        self.assertIn('包含所有履约状态', result['message'])
        own_result = query_service.customer_deal_ranking(self.user, {'scope': 'owned_by_me'})
        self.assertEqual(own_result['data']['total_amount'], Decimal('110.30'))


class AssistantPresentationTests(SimpleTestCase):
    def test_resumed_write_intent_requires_schema_then_prepare_form(self):
        from apps.ai.services.mcp_assistant import mcp_assistant
        from apps.ai.tests_mcp import login_user

        client = MagicMock()
        client.tool_completion.side_effect = [
            {'content': '会议缺少结束时间。'},
            {'tool_calls': [{'id': 'schema', 'function': {'name': 'native_operation_schema', 'arguments': {
                'operation_name': 'system.meeting_reservation.create',
            }}}]},
            {'content': '请补充结束时间。'},
            {'tool_calls': [{'id': 'prepare', 'function': {'name': 'native_operation', 'arguments': {
                'operation_name': 'system.meeting_reservation.create',
                'arguments': {'data': {'title': '版本验证会', 'meeting_date': '2026-11-27'}},
            }}}]},
        ]
        input_result = {'success': True, 'requires_input': True,
                        'input_request': {'tool': 'native_operation', 'arguments': {}}}
        with patch('apps.ai.services.mcp_assistant.AIModelConfig.get_latest_chat_runtime_config', return_value={'model_name': 'test'}), \
                patch('apps.ai.services.mcp_assistant.AIClient.from_config', return_value=client), \
                patch('apps.ai.services.mcp_runtime.project_mcp_runtime.list_tools', return_value=[]), \
                patch('apps.ai.services.mcp_runtime.project_mcp_runtime.call_tool',
                      side_effect=[{'success': True}, input_result]):
            result = mcp_assistant.process(
                login_user(), '继续处理已提交表单。',
                intent_query='请创建一次内部会议；会议主题为版本验证会，日期为2026-11-27；不要跳过确认。')
        self.assertTrue(result['requires_input'], result)
        self.assertEqual(result['input_request']['original_query'],
                         '请创建一次内部会议；会议主题为版本验证会，日期为2026-11-27；不要跳过确认。')
        self.assertEqual(client.tool_completion.call_count, 4)

    def test_only_last_relevant_query_renders_and_sensitive_fields_stay_local(self):
        from apps.ai.services.mcp_assistant import mcp_assistant
        from apps.ai.tests_mcp import login_user

        client = MagicMock()
        client.tool_completion.side_effect = [
            {'tool_calls': [{'id': 'lookup', 'function': {'name': 'business_query', 'arguments': {
                'resource': 'customer', 'operation': 'list', 'filters': {},
            }}}]},
            {'tool_calls': [{'id': 'orders', 'function': {'name': 'business_query', 'arguments': {
                'resource': 'order', 'operation': 'list', 'filters': {'customer_id': 1},
            }}}]},
            {'content': '客户A共有一笔相关订单。'},
        ]
        customer_data = {'success': True, 'data': {'items': [{'id': 1, 'name': 'A', 'phone_number': '13812345678',
                        'email_address': 'private@example.test', 'street_address': 'private-address'}]},
                       'components': [{'type': 'table', 'title': 'all customers', 'rows': [{'name': 'A'}]}], 'result': 'redundant'}
        order_data = {'success': True, 'data': {'items': [{'id': 3, 'order_number': 'A-1', 'amount': 500}]},
                      'components': [{'type': 'table', 'title': 'relevant orders', 'rows': [{'order_number': 'A-1'}]}]}
        def call_tool(_user, _name, arguments):
            return customer_data if arguments['resource'] == 'customer' else order_data
        with patch('apps.ai.services.mcp_assistant.AIModelConfig.get_latest_chat_runtime_config', return_value={'model_name': 'test'}), \
                patch('apps.ai.services.mcp_assistant.AIClient.from_config', return_value=client), \
                patch('apps.ai.services.mcp_runtime.project_mcp_runtime.list_tools', return_value=[]), \
                patch('apps.ai.services.mcp_runtime.project_mcp_runtime.call_tool', side_effect=call_tool):
            result = mcp_assistant.process(login_user(), '查找客户A的订单')
        self.assertTrue(result['success'], result)
        self.assertEqual(result['components'], order_data['components'])
        outbound = client.tool_completion.call_args_list[1].args[0][-1]['content']
        self.assertNotIn('13812345678', outbound)
        self.assertNotIn('private@example.test', outbound)
        self.assertNotIn('private-address', outbound)
        self.assertNotIn('components', outbound)
        self.assertNotIn('redundant', outbound)
        self.assertIn('A', outbound)

    @override_settings(AI_REQUIRE_LOCAL_MODEL=True)
    def test_local_only_policy_blocks_remote_before_any_request(self):
        from apps.ai.utils.ai_client import AIClient, AIClientError

        client = AIClient.from_config({'api_base': 'https://model.example/v1', 'api_key': 'test', 'model_name': 'test'})
        with patch('apps.ai.utils.ai_client.requests.request') as request, self.assertRaises(AIClientError):
            client._make_request('POST', 'https://model.example/v1/chat/completions', json={})
        request.assert_not_called()
