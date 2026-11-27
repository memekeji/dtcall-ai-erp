import json
from unittest.mock import patch, MagicMock

from django.test import TestCase, override_settings
from django.urls import reverse

from apps.ai.models import AIChat, AIChatMessage, AIOperation
from apps.ai.services.chat_input import lookup_options
from apps.ai.services.mcp_assistant import mcp_assistant
from apps.ai.services.mcp_runtime import project_mcp_runtime as runtime
from apps.ai.services.related_actions import _candidate, offer_after_success
from apps.ai.views import AIChatStreamView
from apps.customer.models import Customer, Contact
from apps.personal.models import WorkReport
from apps.user.models import Admin


@override_settings(MIDDLEWARE=['django.contrib.sessions.middleware.SessionMiddleware',
                              'django.contrib.auth.middleware.AuthenticationMiddleware'])
class RelatedActionTests(TestCase):
    source = '帮我提交一份日报，内容：今天见了新客户：示例科技有限公司的高总，联系电话13800000001，交流了ERP需求，请完善内容后提交日报。'

    def setUp(self):
        self.user = Admin.objects.create_user(username='reporter', is_superuser=True)
        self.reviewer = Admin.objects.create_user(username='reviewer', name='审批员')
        self.chat = AIChat.objects.create(user=self.user, title='汇报')
        self.client.force_login(self.user)

    def post(self, route, **data):
        response = self.client.post(reverse('ai:' + route), json.dumps(data), content_type='application/json')
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()

    def confirm(self, preview):
        return self.post('operation_confirm', operation_id=preview['operation_id'], token=preview['confirmation']['token'])

    def test_report_then_separate_customer_consent_and_confirmation(self):
        model = MagicMock()
        model.tool_completion.return_value = {'tool_calls': [{'id':'draft', 'function': {'name':'business_prepare',
            'arguments': {'resource':'work_report','operation':'submit','changes': {'title':'客户走访日报',
            'report_type':'daily','report_date':'2026-11-27','summary':'和示例科技有限公司高总讨论ERP需求，电话[手机号已隐藏]。'}}}}]}
        with patch('apps.ai.services.mcp_assistant.AIModelConfig.get_latest_chat_runtime_config', return_value={'model_name':'fake'}), \
                patch('apps.ai.services.mcp_assistant.AIClient.from_config', return_value=model):
            draft = mcp_assistant.process(self.user, self.source, chat_id=self.chat.pk)
        self.assertEqual(set(draft['task']['input_fields']), {'reviewer_id'})
        self.assertNotIn('13800000001', json.dumps(model.tool_completion.call_args.args[0]))
        self.assertEqual(lookup_options(self.user, draft, 'reviewer_id', '审批员')[0]['value'], self.reviewer.pk)
        draft = AIChatStreamView()._enrich_intent_payload(self.user, self.chat.pk, self.source, draft)
        preview = self.post('operation_input', message_id=draft['ai_message_id'], values={'reviewer_id':self.reviewer.pk})
        self.assertFalse(WorkReport.objects.exists())
        self.assertFalse(Customer.objects.exists())
        self.assertIn('审批员', str(preview['components']))
        result = self.confirm(preview)
        report = WorkReport.objects.get()
        self.assertTrue(report.is_submitted)
        self.assertTrue(report.approval.tasks.filter(handler=self.reviewer, status='pending').exists())
        self.assertIn('13800000001', report.completed_work)
        offer = result['related_offer']
        self.assertIn('示例科技有限公司', offer['content'])
        self.assertFalse(Customer.objects.exists())
        self.assertEqual(AIOperation.objects.count(), 1)
        second = self.post('operation_input', message_id=offer['task']['input_message_id'], values={'accept':True})
        self.assertTrue(second['requires_confirmation'])
        self.assertFalse(Customer.objects.exists())
        self.confirm(second)
        self.assertEqual(Customer.objects.get().name, '示例科技有限公司')
        self.assertEqual(Contact.objects.get().phone, '13800000001')
        self.assertEqual(Contact.objects.get().contact_person, '高总')

    def test_decline_and_duplicate_and_missing_permission(self):
        parent = AIChatMessage.objects.create(chat=self.chat, role='assistant', content='已完成')
        offer = offer_after_success(self.user, parent, self.source, 'query')
        skipped = self.post('operation_input', message_id=offer['task']['input_message_id'], values={'accept':False})
        self.assertTrue(skipped['related_finished'])
        self.assertFalse(AIOperation.objects.exists())
        self.assertFalse(Customer.objects.exists())
        Customer.objects.create(name='示例科技有限公司')
        self.assertIsNone(_candidate(self.user, self.source, 'query'))
        with patch.object(runtime, 'capabilities', return_value=[]):
            self.assertIsNone(_candidate(self.user, self.source, 'query'))

    def test_existing_report_submit_still_needs_target(self):
        with self.assertRaisesMessage(ValueError, '已有目标'):
            runtime.call_tool(self.user, 'business_prepare', {'resource':'work_report','operation':'submit','changes':{}})

    def test_model_can_offer_a_different_authorized_module(self):
        model = MagicMock()
        model.tool_completion.return_value = {'tool_calls':[{'function':{'name':'offer','arguments':{
            'capability':'write.personal_task.create','evidence':'周五回访','changes':{'title':'周五回访'}}}}]}
        with patch('apps.ai.services.related_actions.AIModelConfig.get_latest_chat_runtime_config', return_value={'model_name':'fake'}), \
                patch('apps.ai.services.related_actions.AIClient.from_config', return_value=model):
            args, _question = _candidate(self.user, '本次会议决定周五回访', 'write.meeting.create')
        self.assertEqual(args['resource'], 'personal_task')
        self.assertFalse(AIOperation.objects.exists())
