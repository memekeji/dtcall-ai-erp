import json
from unittest.mock import patch
from django.test import TestCase, RequestFactory
from datetime import timedelta
from django.utils import timezone
from apps.user.models import Admin
from apps.customer.models import Customer, FollowRecord
from apps.crm.models import CRMAuditLog, CRMEvent, SalesTask
from apps.ai.models import AITask, AIOperation
from apps.ai.services.enterprise_agents import enterprise_agent_service as service
from apps.ai.services.operation_service import operation_service


class BusinessAgentTests(TestCase):
    def setUp(self):
        self.user = Admin.objects.create_superuser(username='business-agent', password='test-pass')
        self.other = Admin.objects.create_user(username='business-other')
        self.customer = Customer.objects.create(name='真实客户', belong_uid=self.user.pk)
        self.foreign = Customer.objects.create(name='隔离客户', belong_uid=self.other.pk)
        self.answer = {'summary': '应安排下次回访', 'risk_level': 'low', 'risk_points': [],
            'suggestions': ['核实采购时间'], 'next_actions': [{'action_id': 'create_followup_task',
            'params': {'customer_id': self.customer.pk, 'title': '核实采购时间', 'end_date': '2026-12-20'}}]}

    def analyze(self, answer=None):
        with patch('apps.ai.models.AIModelConfig.get_latest_chat_runtime_config', return_value={'id': 'test-model'}), \
             patch('apps.ai.utils.ai_client.AIClient.from_config') as factory:
            factory.return_value.chat_completion.return_value = json.dumps(answer or self.answer)
            return service.execute(self.user, 'customer_followup_agent', 'profile_analysis', {'customer_id': self.customer.pk})['data']

    def test_customer_analysis_uses_actual_followup_content_and_persists(self):
        FollowRecord.objects.create(customer=self.customer, content='预算已确认', follow_user=self.user)
        result = self.analyze()
        self.assertEqual(result['evidence']['sections']['followups']['items'][0]['content'], '预算已确认')
        self.assertEqual(AITask.objects.get(pk=result['task_id']).status, 'completed')
        self.assertEqual(SalesTask.objects.count(), 0)
        self.assertEqual(FollowRecord.objects.count(), 1)

    def test_history_matches_string_customer_ids_and_preserves_executed_state(self):
        from apps.ai.business_agent_views import BusinessAgentView
        result = self.analyze()
        task = AITask.objects.get(pk=result['task_id'])
        task.task_params['params']['customer_id'] = str(self.customer.pk)
        task.save(update_fields=['task_params'])
        request = RequestFactory().get('/ai/business-agent/?ids=%s' % self.customer.pk)
        request.user = self.user
        with patch('apps.ai.business_agent_views.render') as render:
            BusinessAgentView.as_view()(request)
        self.assertEqual(len(render.call_args.args[2]['bootstrap']['history']), 1)

    def test_suggestion_creates_linked_task_only_once_after_confirmation(self):
        result = self.analyze()
        preview = service.preview_business_action(self.user, result['task_id'], 0)
        self.assertTrue(preview['success'], preview)
        self.assertEqual(SalesTask.objects.count(), 0)
        operation = preview['operation']
        confirmed = operation_service.confirm_operation(operation['id'], operation['token'], self.user)
        self.assertTrue(confirmed['success'], confirmed)
        task = SalesTask.objects.get()
        self.assertEqual(task.customer_id, self.customer.pk)
        self.assertEqual(task.owner_id, self.user.pk)
        self.assertEqual(task.status, 'pending')
        self.assertTrue(CRMAuditLog.objects.filter(object_id=str(task.pk), source='crm.business_agent').exists())
        event = CRMEvent.objects.get(aggregate_id=str(task.pk), event_type='sales_task.created')
        self.assertEqual(event.payload['customer_id'], self.customer.pk)
        self.assertEqual(AIOperation.objects.get(pk=operation['id']).status, 'executed')
        self.assertFalse(operation_service.confirm_operation(operation['id'], operation['token'], self.user)['success'])
        self.assertEqual(SalesTask.objects.count(), 1)

    def test_preview_can_resume_and_expired_preview_is_replaced(self):
        result = self.analyze()
        first = service.preview_business_action(self.user, result['task_id'], 0)
        again = service.preview_business_action(self.user, result['task_id'], 0)
        self.assertEqual(first['operation'], again['operation'])
        operation = AIOperation.objects.get(pk=first['operation']['id'])
        confirmation = operation.confirmation
        confirmation.expires_at = timezone.now() - timedelta(seconds=1)
        confirmation.save(update_fields=['expires_at'])
        fresh = service.preview_business_action(self.user, result['task_id'], 0)
        self.assertNotEqual(first['operation']['id'], fresh['operation']['id'])
        operation.refresh_from_db()
        self.assertEqual(operation.status, 'cancelled')
        self.assertEqual(SalesTask.objects.count(), 0)

    def test_common_confirmation_rechecks_agent_disabled_and_revoked_scope(self):
        result = self.analyze()
        preview = service.preview_business_action(self.user, result['task_id'], 0)['operation']
        service.save_business_config(self.user, 'customer_followup_agent', {'enabled': False})
        denied = operation_service.confirm_operation(preview['id'], preview['token'], self.user)
        self.assertFalse(denied['success'], denied)
        self.assertEqual(SalesTask.objects.count(), 0)
        service.save_business_config(self.user, 'customer_followup_agent', {'enabled': True})
        self.user.is_superuser = False
        self.user.save(update_fields=['is_superuser'])
        denied = operation_service.confirm_operation(preview['id'], preview['token'], self.user)
        self.assertFalse(denied['success'], denied)
        self.assertEqual(SalesTask.objects.count(), 0)

    def test_business_view_validates_ids_json_and_authentication(self):
        from apps.ai.business_agent_views import BusinessAgentView
        factory = RequestFactory()
        for suffix in ('ids=-1', 'ids=bad', 'ids=' + ','.join(map(str, range(1, 23)))):
            request = factory.get('/ai/business-agent/?' + suffix)
            request.user = self.user
            self.assertEqual(BusinessAgentView.as_view()(request).status_code, 400)
        request = factory.post('/ai/business-agent/', data='[]', content_type='application/json')
        request.user = self.user
        self.assertEqual(BusinessAgentView.as_view()(request).status_code, 400)
        request = factory.get('/ai/business-agent/')
        request.user = self.other
        self.assertEqual(BusinessAgentView.as_view()(request).status_code, 403)

    def test_task_is_visible_and_completable_in_existing_crm_center(self):
        from apps.customer.crm_views import crm_activity_task_center, crm_task_complete
        result = self.analyze()
        preview = service.preview_business_action(self.user, result['task_id'], 0)['operation']
        self.assertTrue(operation_service.confirm_operation(preview['id'], preview['token'], self.user)['success'])
        task = SalesTask.objects.get()
        factory = RequestFactory()
        request = factory.get('/customer/crm/activities-tasks/')
        request.user = self.user
        self.assertContains(crm_activity_task_center(request), task.title)
        request = factory.post('/customer/crm/tasks/%s/complete/' % task.pk, data='{}', content_type='application/json')
        request.user = self.user
        self.assertEqual(crm_task_complete(request, task.pk).status_code, 200)
        task.refresh_from_db()
        self.assertEqual(task.status, 'completed')

    def test_followup_update_preserves_original_author_and_type(self):
        from apps.ai.services.action_contracts import AIActionRequest
        from apps.ai.services.module_adapters.followup import FollowupModuleAdapter
        followup = FollowRecord.objects.create(customer=self.customer, follow_user=self.other,
            content='原始内容', follow_type='visit')
        result = FollowupModuleAdapter().execute(AIActionRequest(resource='followup', operation='update',
            object_ids=[followup.pk], changes={'content': '核实后的内容'}), self.user)
        self.assertTrue(result['success'], result)
        followup.refresh_from_db()
        self.assertEqual(followup.follow_user_id, self.other.pk)
        self.assertEqual(followup.follow_type, 'visit')

    def test_followup_datetime_respects_database_timezone_mode(self):
        from django.test import override_settings
        from apps.ai.services.action_contracts import AIActionRequest
        from apps.ai.services.module_adapters.followup import FollowupModuleAdapter
        for use_tz in (False, True):
            with self.subTest(use_tz=use_tz), override_settings(USE_TZ=use_tz):
                result = FollowupModuleAdapter().execute(AIActionRequest(resource='followup', operation='create', changes={
                    'customer_id': self.customer.pk, 'content': '已核实', 'next_follow_time': '2026-12-20T10:00:00+08:00'}), self.user)
                self.assertTrue(result['success'], result)

    def test_another_user_cannot_apply_saved_analysis(self):
        result = self.analyze()
        with self.assertRaises(PermissionError):
            service.preview_business_action(self.other, result['task_id'], 0)

    def test_model_cannot_switch_customer_or_claim_contact_performed(self):
        self.answer['next_actions'][0]['params']['customer_id'] = self.foreign.pk
        with self.assertRaises(ValueError):
            self.analyze()
        self.answer['next_actions'] = [{'action_id': 'log_followup_record', 'params': {
            'customer_id': self.customer.pk, 'content': '已电话联系'}}]
        with self.assertRaises(ValueError):
            self.analyze()
        self.assertEqual(FollowRecord.objects.count(), 0)

    def test_recheck_permissions_when_applying_analysis(self):
        result = self.analyze()
        self.user.is_superuser = False
        self.user.save(update_fields=['is_superuser'])
        with self.assertRaises(PermissionError):
            service.preview_business_action(self.user, result['task_id'], 0)
        self.assertEqual(SalesTask.objects.count(), 0)

    def test_personal_configuration_is_validated_and_not_shared(self):
        service.save_business_config(self.user, 'customer_followup_agent', {'enabled': False, 'objective': '优先确认续约时间'})
        self.assertFalse(service.get_business_config(self.user, 'customer_followup_agent')['enabled'])
        self.assertTrue(service.get_business_config(self.other, 'customer_followup_agent')['enabled'])
        with self.assertRaisesMessage(ValueError, '停用'):
            self.analyze()
        with self.assertRaises(ValueError):
            service.save_business_config(self.user, 'customer_followup_agent', {'enabled': 'false'})

    def test_adapter_rejects_out_of_scope_and_unknown_fields(self):
        from apps.ai.services.action_contracts import AIActionRequest
        from apps.ai.services.module_adapters.followup import FollowupModuleAdapter
        self.other.has_perm = lambda code: True
        adapter = FollowupModuleAdapter()
        result = adapter.preview(AIActionRequest(resource='followup', operation='create', changes={
            'customer_id': self.customer.pk, 'content': 'test'}), self.other)
        self.assertFalse(result['success'])
        result = adapter.validate(AIActionRequest(resource='followup', operation='create', changes={
            'customer_id': self.customer.pk, 'content': 'test', 'follow_user_id': self.user.pk}))
        self.assertFalse(result['success'])


class BusinessAgentPermissionTests(TestCase):
    def setUp(self):
        from django.conf import settings
        from django.test import override_settings
        from django.contrib.auth.models import Permission
        from django.core.cache import cache
        self.override = override_settings(MIDDLEWARE=[item for item in settings.MIDDLEWARE if item not in {
            'apps.system.middleware.database_setup_middleware.DatabaseSetupMiddleware',
            'apps.system.middleware.deployment_license.DeploymentLicenseMiddleware'}])
        self.override.enable()
        self.addCleanup(self.override.disable)
        cache.clear()
        self.addCleanup(cache.clear)
        self.user = Admin.objects.create_user(username='ordinary-agent', status=1)
        self.other = Admin.objects.create_user(username='ordinary-other', status=1)
        self.customer = Customer.objects.create(name='可见客户', belong_uid=self.user.pk)
        self.foreign = Customer.objects.create(name='其他客户', belong_uid=self.other.pk)
        self.permission = Permission.objects.get(content_type__app_label='user', codename='view_customer')
        self.client.force_login(self.user)

    def test_dispatcher_uses_selected_business_grants_not_ai_menu_grants(self):
        self.assertEqual(self.client.get('/ai/business-agent/?agent_id=personal_execution_agent&mode=entry').status_code, 200)
        self.assertEqual(self.client.get('/ai/business-agent/?mode=entry').status_code, 403)
        self.user.user_permissions.add(self.permission)
        from django.core.cache import cache
        cache.clear()
        self.assertEqual(self.client.get('/ai/business-agent/?ids=%s' % self.customer.pk).status_code, 200)
        self.assertEqual(self.client.get('/ai/business-agent/?ids=%s' % self.foreign.pk).status_code, 403)
        self.client.logout()
        self.assertIn(self.client.get('/ai/business-agent/').status_code, (302, 401))

    def test_customer_view_does_not_grant_followups_orders_or_writes(self):
        self.user.user_permissions.add(self.permission)
        evidence, _ = service._analysis_evidence('customer_profile_analysis', self.user, {'customer_id': self.customer.pk})
        self.assertNotIn('followups', evidence['sections'])
        self.assertNotIn('orders', evidence['sections'])
        from apps.ai.services.module_adapters.sales_task import SalesTaskModuleAdapter
        from apps.ai.services.action_contracts import AIActionRequest
        action = AIActionRequest(resource='sales_task', operation='create', changes={
            'customer_id': self.customer.pk, 'title': '不能越权新建'})
        self.assertFalse(SalesTaskModuleAdapter().preview(action, self.user)['success'])

    def test_mcp_sales_tasks_require_write_grant_and_scope(self):
        from django.contrib.auth.models import Permission
        from apps.ai.services.mcp_runtime import ProjectMCPRuntime
        from apps.ai.services.module_adapters.sales_task import SalesTaskModuleAdapter
        from apps.ai.services.action_contracts import AIActionRequest
        runtime = ProjectMCPRuntime()
        self.assertFalse(any(item['resource'] == 'sales_task' for item in runtime.capabilities(self.user)))
        self.user.user_permissions.add(Permission.objects.get(
            content_type__app_label='user', codename='add_follow_record'))
        capabilities = [item for item in runtime.capabilities(self.user) if item['resource'] == 'sales_task']
        self.assertEqual(len(capabilities), 1)
        self.assertEqual(capabilities[0]['operations'], ['create'])
        for customer, allowed in ((self.customer, True), (self.foreign, False)):
            action = AIActionRequest(resource='sales_task', operation='create', changes={
                'customer_id': customer.pk, 'title': '确认采购时间'})
            self.assertEqual(SalesTaskModuleAdapter().preview(action, self.user)['success'], allowed)

    def test_csrf_protection_remains_on_business_writes(self):
        from django.test import Client
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.user)
        self.assertEqual(client.post('/ai/business-agent/', data=json.dumps({'mode': 'config',
            'agent_id': 'personal_execution_agent', 'config': {'enabled': False}}),
            content_type='application/json').status_code, 403)

    def test_all_registered_business_entries_open_for_authorized_administrator(self):
        self.user.is_superuser = True
        self.user.save(update_fields=['is_superuser'])
        for agent_id in service._agents:
            with self.subTest(agent_id=agent_id):
                response = self.client.get('/ai/business-agent/', {'agent_id': agent_id})
                self.assertEqual(response.status_code, 200, response.content[:300])

    def test_history_and_confirmation_reject_revoked_evidence_permission(self):
        from django.contrib.auth.models import Permission
        from django.core.cache import cache
        from apps.ai.business_agent_views import BusinessAgentView
        self.user.user_permissions.add(self.permission, *Permission.objects.filter(
            content_type__app_label='user', codename__in=['view_follow_record', 'add_follow_record']))
        task = AITask.objects.create(user=self.user, task_type='agent_analysis', status='completed',
            task_params={'handler': 'customer_profile_analysis', 'params': {'customer_id': self.customer.pk}},
            result={'evidence': {'permissions': ['customer_list', 'followup_list']}, 'next_actions': []})
        service.check_analysis_permissions(self.user, task)
        self.user.user_permissions.remove(Permission.objects.get(content_type__app_label='user', codename='view_follow_record'))
        cache.clear()
        with self.assertRaises(PermissionError):
            service.preview_business_action(self.user, task.pk, 0)
        request = RequestFactory().get('/ai/business-agent/?ids=%s' % self.customer.pk)
        request.user = self.user
        with patch('apps.ai.business_agent_views.render') as render:
            BusinessAgentView.as_view()(request)
        self.assertEqual(render.call_args.args[2]['bootstrap']['history'], [])
