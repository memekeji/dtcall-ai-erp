import json
from unittest.mock import patch

from django.test import TestCase, RequestFactory

from apps.ai.business_agent_views import BusinessAgentView
from apps.ai.models import AITask
from apps.ai.services.enterprise_agents import enterprise_agent_service as service
from apps.user.models import Admin


class BusinessAgentCoverageTests(TestCase):
    def setUp(self):
        self.user = Admin.objects.create_superuser(username='coverage-admin', password='local-test')

    def analyze(self, agent_id, params, actions=None):
        action = next(item for item in service._agents[agent_id].actions if item.execution_mode == 'analysis')
        answer = {'summary': '依据当前业务数据安排下一步处理', 'risk_level': 'unknown',
            'risk_points': [], 'suggestions': ['核实待办'], 'next_actions': actions or []}
        with patch('apps.ai.models.AIModelConfig.get_latest_chat_runtime_config', return_value={'id': 'coverage-model'}), \
                patch('apps.ai.utils.ai_client.AIClient.from_config') as client:
            client.return_value.chat_completion.return_value = json.dumps(answer)
            return service.execute(self.user, agent_id, action.id, params)['data']

    def test_meeting_table_returns_visible_records_and_count(self):
        from django.contrib.auth.models import Permission
        from django.utils import timezone
        from apps.oa.models import MeetingRecord

        viewer = Admin.objects.create_user(username='coverage-meeting-viewer')
        viewer.user_permissions.add(Permission.objects.get(
            content_type__app_label='user', codename='view_meeting_record',
        ))
        other = Admin.objects.create_user(username='coverage-other')
        now = timezone.now()
        visible = MeetingRecord.objects.create(
            title='可见会议', host=viewer, meeting_date=now,
            meeting_end_time=now + timezone.timedelta(hours=1),
        )
        MeetingRecord.objects.create(
            title='其他会议', host=other, meeting_date=now,
            meeting_end_time=now + timezone.timedelta(hours=1),
        )
        self.client.force_login(viewer)
        self.assertEqual(self.client.get('/oa/meeting/list/').status_code, 200)
        response = self.client.get('/oa/meeting/datalist/', {'page': 1, 'limit': 1},
                                   HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload['code'], 0)
        self.assertEqual(payload['count'], 1)
        self.assertEqual([row['id'] for row in payload['data']], [visible.pk])

    def test_each_agent_has_a_resolved_business_return_path(self):
        from django.urls import resolve
        for agent_id in service._agents:
            with self.subTest(agent=agent_id):
                page = service.business_page(self.user, agent_id)
                self.assertTrue(page['url'].startswith('/'))
                resolve(page['url'])

    def test_business_page_permissions_map_to_real_role_nodes(self):
        from apps.ai.services.permission_guard import permission_candidates
        from apps.user.config.permission_nodes import get_all_permission_codenames
        codes = set(get_all_permission_codenames())
        expected = {
            'customer_followup_agent': 'user.view_follow_record',
            'project_risk_agent': 'project.view_project',
            'production_dispatch_agent': 'user.view_production_plan',
            'inventory_health_agent': 'user.view_inventory',
            'contract_review_agent': 'user.view_contract',
            'finance_ops_agent': 'user.view_finance',
            'approval_workbench_agent': 'user.view_approval_request',
            'workforce_planning_agent': 'department.view_department',
            'meeting_coordination_agent': 'user.view_meeting_record',
            'document_flow_agent': 'user.view_document_view',
            'admin_communication_agent': 'message.view_message_center',
            'disk_collaboration_agent': 'user.view_disk',
            'employee_masterdata_agent': 'user.view_employee',
            'order_fulfillment_agent': 'user.view_customer_order',
        }
        for agent_id, permission in expected.items():
            with self.subTest(agent=agent_id):
                candidates = permission_candidates(permission)
                self.assertTrue(any(candidate.split('.', 1)[1] in codes
                    for candidate in candidates if candidate.startswith('user.')))

    def test_all_overview_agents_run_real_queries_and_persist_without_writes(self):
        object_agents = {'customer_followup_agent', 'project_risk_agent', 'production_dispatch_agent', 'contract_review_agent'}
        for agent_id in service._agents.keys() - object_agents:
            with self.subTest(agent=agent_id):
                result = self.analyze(agent_id, {'amount': '100', 'record_date': '2026-12-10'} if agent_id == 'finance_ops_agent' else {})
                self.assertTrue(result['evidence']['sections'])
                self.assertEqual(AITask.objects.get(pk=result['task_id']).status, 'completed')

    def test_every_business_workbench_has_action_configuration_and_return_path(self):
        for agent_id in service._agents:
            request = RequestFactory().get('/ai/business-agent/', {'agent_id': agent_id})
            request.user = self.user
            with self.subTest(agent=agent_id), patch('apps.ai.business_agent_views.render') as render:
                BusinessAgentView.as_view()(request)
                data = render.call_args.args[2]['bootstrap']
                self.assertTrue(data['business_page']['url'])
                self.assertTrue(data['actions'])

    def test_position_adapter_cannot_write_outside_department_scope(self):
        from apps.ai.services.action_contracts import AIActionRequest
        from apps.ai.services.module_adapters.position import PositionModuleAdapter
        from apps.department.models import Department
        from apps.user.models import Admin, Position

        visible_department = Department.objects.create(name='岗位可见部门', code='POS-A')
        hidden_department = Department.objects.create(name='岗位越权部门', code='POS-B')
        operator = Admin.objects.create_user(username='position-operator', did=visible_department.pk)
        hidden_position = Position.objects.create(title='越权岗位', did=hidden_department.pk)
        adapter = PositionModuleAdapter()
        permission = patch.object(adapter, '_check_permission', return_value={'allowed': True, 'message': 'allowed'})
        permission.start()
        self.addCleanup(permission.stop)

        create_result = adapter.preview(AIActionRequest(
            resource='position', operation='create', changes={'title': '越权新岗位', 'did': hidden_department.pk}), operator)
        self.assertFalse(create_result['success'])
        with self.assertRaises(PermissionError):
            adapter.preview(AIActionRequest(
                resource='position', operation='update', object_ids=[hidden_position.pk], changes={'title': '越权更新'}), operator)
        with self.assertRaises(PermissionError):
            adapter.preview(AIActionRequest(
                resource='position', operation='delete', object_ids=[hidden_position.pk]), operator)

    def test_department_scope_limits_employee_positions_and_employee_actions(self):
        from apps.ai.services.module_adapters.employee import EmployeeModuleAdapter
        from apps.ai.services.query_service import QueryService
        from apps.department.models import Department
        from apps.user.models import Admin, Position

        visible_department = Department.objects.create(name='可见部门', code='SCOPE-A')
        hidden_department = Department.objects.create(name='不可见部门', code='SCOPE-B')
        operator = Admin.objects.create_user(username='scope-operator', did=visible_department.pk)
        visible = Admin.objects.create_user(username='scope-visible', did=visible_department.pk)
        visible.name = '可见员工'
        visible.save(update_fields=['name'])
        hidden = Admin.objects.create_user(username='scope-hidden', did=hidden_department.pk)
        hidden.name = '越权员工'
        hidden.save(update_fields=['name'])
        Position.objects.create(title='可见岗位', did=visible_department.pk)
        Position.objects.create(title='不可见岗位', did=hidden_department.pk)

        employees = QueryService().handle_employee_list({}, operator)['items']
        positions = QueryService().handle_position_list({}, operator)['items']
        self.assertEqual({item['id'] for item in employees}, {operator.pk, visible.pk})
        self.assertEqual({item['name'] for item in positions}, {'可见岗位'})
        with self.assertRaises(PermissionError):
            EmployeeModuleAdapter()._get_employee_for_action(hidden.pk, operator)
        self.assertEqual(EmployeeModuleAdapter()._get_employee_for_action(visible.pk, operator).pk, visible.pk)

    def test_each_agent_can_apply_a_real_suggestion_through_confirmation(self):
        from datetime import date, datetime
        from apps.approval.models import Approval, ApprovalFlow, ApprovalStep, ApprovalTask
        from apps.contract.models import Contract
        from apps.customer.models import Customer, CustomerOrder
        from apps.department.models import Department
        from apps.disk.models import DiskFile
        from apps.inventory.models import InventoryItem
        from apps.oa.models import MeetingRecord
        from apps.personal.models import PersonalTask
        from apps.production.models import ProductionPlan
        from apps.project.models import Project
        from apps.system.models import Notice, Document, DocumentCategory
        from apps.ai.models import AIOperation
        from apps.ai.services.operation_service import operation_service
        customer = Customer.objects.create(name='场景客户', belong_uid=self.user.pk)
        project = Project.objects.create(name='场景项目', code='FLOW-P', creator=self.user)
        plan = ProductionPlan.objects.create(name='场景排产', code='FLOW-PLAN', quantity=10, unit='件',
            plan_start_date=date(2026, 12, 10), plan_end_date=date(2026, 12, 20))
        material = InventoryItem.objects.create(name='场景物料', code='FLOW-ITEM', unit='件')
        contract = Contract.objects.create(name='场景合同', code='FLOW-CON', admin_id=self.user.pk, content='按期交付')
        department = Department.objects.create(name='场景部门', code='FLOW-D')
        employee = Admin.objects.create_user(username='flow-employee', did=department.pk)
        meeting = MeetingRecord.objects.create(title='场景会议', meeting_date=datetime(2026, 12, 11, 9), meeting_end_time=datetime(2026, 12, 11, 10), host=self.user)
        category = DocumentCategory.objects.create(name='场景分类', code='FLOW')
        document = Document.objects.create(title='场景公文', document_number='FLOW-DOC', category=category, author=self.user, content='待核实')
        notice = Notice.objects.create(title='场景公告', content='待通知', author=self.user)
        file = DiskFile.objects.create(name='原文件.txt', original_name='原文件.txt', file_path='test-only.txt', owner=self.user)
        personal = PersonalTask.objects.create(title='场景待办', user=self.user)
        order = CustomerOrder.objects.create(
            customer=customer,
            order_number='FLOW-ORDER',
            product_name='场景商品',
            amount=100,
            order_date=date(2026, 12, 10),
            create_user=self.user,
        )
        flow = ApprovalFlow.objects.create(name='场景审批', code='FLOW-APP')
        step = ApprovalStep.objects.create(flow=flow, step_name='审核', step_order=1, step_type='specific_user', approver=self.user)
        approval = Approval.objects.create(title='场景申请', flow=flow, applicant_id=self.user.pk, status=1, current_step_order=1)
        approval_task = ApprovalTask.objects.create(approval=approval, step=step, handler=self.user, status='pending')
        cases = [
            ('customer_followup_agent', {'customer_id': customer.pk}, 'create_followup_task', {'customer_id': customer.pk, 'title': '确认采购'}),
            ('project_risk_agent', {'project_id': project.pk}, 'create_project_remediation_task', {'project_id': project.pk, 'title': '核对进度'}),
            ('production_dispatch_agent', {'plan_id': plan.pk}, 'adjust_production_plan', {'plan_id': plan.pk, 'priority': '3'}),
            ('inventory_health_agent', {'item_id': material.pk}, 'update_inventory_thresholds', {'item_id': material.pk, 'safety_stock': '20'}),
            ('contract_review_agent', {'contract_id': contract.pk}, 'approve_contract', {'contract_id': contract.pk}),
            ('finance_ops_agent', {'amount': '100', 'record_date': '2026-12-10'}, 'create_income_record', {'amount': '100', 'income_date': '2026-12-10'}),
            ('approval_workbench_agent', {'task_id': approval_task.pk}, 'approve_approval_task', {'task_id': approval_task.pk, 'comment': '核对后通过'}),
            ('workforce_planning_agent', {'department_id': department.pk}, 'create_position', {'title': '场景岗位', 'did': department.pk}),
            ('meeting_coordination_agent', {'meeting_id': meeting.pk}, 'create_meeting', {'title': '下次协调会', 'meeting_date': '2026-12-12T09:00:00', 'meeting_end_time': '2026-12-12T10:00:00'}),
            ('document_flow_agent', {'document_id': document.pk}, 'create_document', {'title': '修订草稿', 'document_number': 'FLOW-DOC2', 'category_id': category.pk, 'content': '核实后提交'}),
            ('admin_communication_agent', {'notice_id': notice.pk}, 'send_message', {'title': '核对通知', 'content': '请核实', 'user_id': employee.pk}),
            ('disk_collaboration_agent', {'file_id': file.pk}, 'rename_disk_file', {'file_id': file.pk, 'name': '核实后文件.txt'}),
            ('personal_execution_agent', {'personal_task_id': personal.pk}, 'create_personal_task', {'title': '核实关键事项'}),
            ('employee_masterdata_agent', {'employee_id': employee.pk}, 'adjust_employee_status', {'employee_id': employee.pk, 'is_lock': '1'}),
            ('order_fulfillment_agent', {'order_id': order.pk}, 'create_sales_order', {'customer_id': customer.pk, 'order_number': 'FLOW-ORDER2', 'product_name': '场景商品', 'amount': '10', 'order_date': '2026-12-10'}),
        ]
        for agent_id, params, action_id, changes in cases:
            with self.subTest(agent=agent_id):
                result = self.analyze(agent_id, params, [{'action_id': action_id, 'params': changes}])
                if agent_id != 'finance_ops_agent':
                    self.assertIn('object', result['evidence'])
                preview = service.preview_business_action(self.user, result['task_id'], 0)
                self.assertTrue(preview['success'], preview)
                op = preview['operation']
                self.assertEqual(AIOperation.objects.get(pk=op['id']).status, 'preview')
                done = operation_service.confirm_operation(op['id'], op['token'], self.user)
                self.assertTrue(done['success'], done)
                self.assertTrue(done['gateway_result']['change_set'])
                self.assertEqual(AIOperation.objects.get(pk=op['id']).status, 'executed')
