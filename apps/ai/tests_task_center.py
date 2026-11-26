import uuid
from unittest.mock import patch

from django.test import RequestFactory, TestCase
from django.utils import timezone

from apps.ai.models import AITask, AIWorkflow, AIWorkflowExecution, WorkflowNode, WorkflowConnection
from apps.ai.services.task_center_service import TaskCenterError, task_center_service
from apps.ai.services.workflow_service import WorkflowService
from apps.user.models import Admin


class WorkflowRuntimeRegressionTests(TestCase):
    def setUp(self):
        self.user = Admin.objects.create_superuser(username='runtime-admin', password='test-pass')
        self.service = WorkflowService()
        self.workflow = self.service.create_workflow(name='执行回归', owner=self.user)
        self.workflow.status = 'published'
        self.workflow.save()

    def test_default_workflow_preserves_real_input_and_terminal_status(self):
        execution = self.service.execute_workflow(self.workflow.pk, self.user, {'amount': 0, 'approved': False})
        self.assertEqual(execution.status, 'completed', execution.error_message)
        self.assertEqual(execution.output_data['input_data'], {'amount': 0, 'approved': False})
        self.assertEqual(execution.node_executions.filter(status='completed').count(), 2)
        self.assertNotIn('_execution_user_id', str(execution.output_data))

    def test_raw_database_input_rejects_non_select_sql(self):
        from apps.ai.processors.data_processor import DataInputProcessor

        processor = DataInputProcessor('data_input')
        with self.assertRaisesMessage(PermissionError, '仅允许单条 SELECT 查询'):
            processor._read_database_data({'database_config': {'query': 'UPDATE customer_customer SET name = "x"'}})

        with self.assertRaisesMessage(PermissionError, '仅允许单条 SELECT 查询'):
            processor._read_database_data({'database_config': {'query': 'SELECT 1; SELECT 2'}})

    def test_failed_processor_stops_downstream_without_retry(self):
        with patch('apps.ai.processors.basic_processor.StartProcessor.execute', return_value={'success': False, 'error': '真实执行失败'}) as run:
            execution = self.service.execute_workflow(self.workflow.pk, self.user, {})
        self.assertEqual(execution.status, 'failed')
        self.assertIn('真实执行失败', execution.error_message)
        self.assertEqual(run.call_count, 1)
        self.assertEqual(execution.node_executions.count(), 1)
        self.assertEqual(execution.node_executions.get().status, 'failed')

    def test_cycle_rejected_before_execution(self):
        start, end = list(self.workflow.nodes.order_by('position_x'))
        WorkflowConnection.objects.create(workflow=self.workflow, source_node=end, target_node=start)
        with self.assertRaisesMessage(Exception, '循环'):
            self.service.execute_workflow(self.workflow.pk, self.user, {})
        self.assertFalse(AIWorkflowExecution.objects.filter(workflow=self.workflow).exists())

    def test_foreign_connection_rejected_atomically(self):
        foreign = self.service.create_workflow(name='其他流程', owner=self.user).nodes.first()
        nodes = [{'id': str(n.pk), 'type': n.node_type, 'config': n.config} for n in self.workflow.nodes.all()]
        original = set(self.workflow.nodes.values_list('pk', flat=True))
        with self.assertRaisesMessage(Exception, '连接'):
            self.service.update_workflow_nodes(self.workflow.pk, nodes, [{'source': nodes[0]['id'], 'target': str(foreign.pk)}])
        self.assertEqual(set(self.workflow.nodes.values_list('pk', flat=True)), original)
        self.assertEqual(self.workflow.connections.count(), 1)

    def test_condition_branches_and_join_execute_once(self):
        start, end = list(self.workflow.nodes.order_by('position_x'))
        self.workflow.connections.all().delete()
        condition = WorkflowNode.objects.create(workflow=self.workflow, node_type='condition', name='金额判断', config={'condition_type': 'if_else', 'condition_expression': 'amount >= 0 and approved == False'})
        yes = WorkflowNode.objects.create(workflow=self.workflow, node_type='end', name='命中', config={'result_type': 'success'})
        no = WorkflowNode.objects.create(workflow=self.workflow, node_type='end', name='未命中', config={'result_type': 'success'})
        for source, target, port in [(start, condition, None), (condition, yes, 'true'), (condition, no, 'false'), (yes, end, None), (no, end, None)]:
            WorkflowConnection.objects.create(workflow=self.workflow, source_node=source, target_node=target, source_handle=port)
        for amount, expected, skipped in [(0, yes, no), (-1, no, yes)]:
            execution = self.service.execute_workflow(self.workflow.pk, self.user, {'amount': amount, 'approved': False})
            self.assertEqual(execution.status, 'completed', execution.error_message)
            self.assertEqual(execution.node_executions.filter(node=end, status='completed').count(), 1)
            self.assertEqual(execution.node_executions.get(node=expected).status, 'completed')
            self.assertEqual(execution.node_executions.get(node=skipped).status, 'skipped')

    def test_unknown_condition_variable_is_error(self):
        from apps.ai.processors.condition_processor import SafeExpressionEvaluator
        with self.assertRaises(ValueError):
            SafeExpressionEvaluator.safe_eval('missing > 2', {})
        with self.assertRaises(ValueError):
            SafeExpressionEvaluator.safe_eval('__import__("os")', {})

    def test_config_validation_returns_consistent_contract(self):
        from apps.ai.processors import validate_node_config
        self.assertEqual(validate_node_config('start', {'trigger_type': 'manual', 'input_config': {}}), {'valid': True, 'errors': []})
        self.assertFalse(validate_node_config('start', {})['valid'])

    def test_private_workflow_denies_other_user(self):
        other = Admin.objects.create_user(username='runtime-other', password='test-pass')
        with self.assertRaises(PermissionError):
            self.service.execute_workflow(self.workflow.pk, other, {})


class TaskCenterServiceTests(TestCase):
    def setUp(self):
        self.owner = Admin.objects.create_user(username='task-owner', password='test-pass')
        self.other = Admin.objects.create_user(username='task-other', password='test-pass')
        self.admin = Admin.objects.create_superuser(
            username='task-admin', email='task-admin@example.com', password='test-pass'
        )
        self.workflow = AIWorkflow.objects.create(
            name='客户复盘工作流', status='published', owner=self.owner, created_by=self.owner
        )

    def test_rows_merge_business_and_workflow_tasks_for_owner(self):
        business = AITask.objects.create(
            user=self.owner,
            task_type='customer_analysis',
            task_params={'customer_id': 7},
            status='completed',
            started_at=timezone.now(),
            completed_at=timezone.now(),
        )
        execution = AIWorkflowExecution.objects.create(
            workflow=self.workflow,
            created_by=self.owner,
            status='failed',
            error_message='模型请求超时',
        )
        AITask.objects.create(
            user=self.other,
            task_type='expense_audit',
            task_params={'expense_id': 8},
            status='completed',
        )

        rows = task_center_service.list_rows(self.owner)

        self.assertEqual({row.key for row in rows}, {f'business:{business.pk}', f'workflow:{execution.pk}'})
        workflow_row = next(row for row in rows if row.source == 'workflow')
        self.assertEqual(workflow_row.error_message, '模型请求超时')
        self.assertTrue(workflow_row.can_retry)

    def test_superuser_can_filter_all_failed_tasks(self):
        failed_business = AITask.objects.create(
            user=self.other,
            task_type='project_risk',
            task_params={'project_id': 3},
            status='failed',
            error_message='模型不可用',
        )
        AITask.objects.create(
            user=self.owner,
            task_type='customer_analysis',
            task_params={'customer_id': 7},
            status='completed',
        )

        rows = task_center_service.list_rows(self.admin, status='failed')

        self.assertEqual([row.key for row in rows], [f'business:{failed_business.pk}'])

    @patch('apps.ai.services.task_center_service.AIAnalysisService.analyze_customer')
    def test_retry_business_task_records_parent_lineage(self, analyze_customer):
        failed = AITask.objects.create(
            user=self.owner,
            task_type='customer_analysis',
            task_params={'customer_id': 17},
            status='failed',
        )

        def create_retry(*, user, customer_id, **kwargs):
            child = AITask.objects.create(
                user=user,
                task_type='customer_analysis',
                task_params={'customer_id': customer_id},
                status='completed',
                parent_task=kwargs['parent_task'],
                retry_count=kwargs['retry_count'],
            )
            return {'success': True, 'task_id': child.pk}

        analyze_customer.side_effect = create_retry

        child = task_center_service.retry(f'business:{failed.pk}', self.owner)

        self.assertEqual(child.parent_task, failed)
        self.assertEqual(child.retry_count, 1)
        analyze_customer.assert_called_once_with(
            user=self.owner,
            customer_id=17,
            parent_task=failed,
            retry_count=1,
        )

    def test_cancel_rejects_terminal_task(self):
        task = AITask.objects.create(
            user=self.owner,
            task_type='document_summary',
            task_params={},
            status='completed',
        )

        with self.assertRaisesMessage(TaskCenterError, '当前状态不能取消'):
            task_center_service.cancel(f'business:{task.pk}', self.owner)

    def test_cancel_pending_business_task_sets_cancelled_status(self):
        task = AITask.objects.create(
            user=self.owner,
            task_type='document_summary',
            task_params={},
            status='pending',
        )

        cancelled = task_center_service.cancel(f'business:{task.pk}', self.owner)

        self.assertEqual(cancelled.status, 'cancelled')
        self.assertTrue(cancelled.cancel_requested)
        self.assertIsNotNone(cancelled.completed_at)

    def test_workflow_executor_stops_before_next_node_when_cancel_requested(self):
        from asgiref.sync import async_to_sync
        from apps.ai.services.enhanced_workflow_engine import workflow_engine
        workflow = WorkflowService().create_workflow(name='取消执行', owner=self.owner)
        workflow.status = 'published'
        workflow.save()
        execution = AIWorkflowExecution.objects.create(
            workflow=workflow,
            created_by=self.owner,
            status='pending',
            cancel_requested=True,
        )
        with patch.object(workflow_engine, '_execute_node') as execute_node:
            async_to_sync(workflow_engine.execute_workflow)(str(execution.pk))

        execute_node.assert_not_called()
        execution.refresh_from_db()
        self.assertEqual(execution.status, 'cancelled')
        self.assertIsNotNone(execution.completed_at)


class TaskCenterViewTests(TestCase):
    def setUp(self):
        self.user = Admin.objects.create_superuser(
            username='task-viewer', email='task-viewer@example.com', password='test-pass'
        )
        self.client.force_login(self.user)

    def test_task_center_page_uses_compact_operational_layout(self):
        response = self.client.get('/ai/tasks/')

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '任务运营中心')
        self.assertContains(response, '业务AI任务')
        self.assertContains(response, '工作流执行')
        self.assertContains(response, '失败诊断')

    def test_task_action_rejects_invalid_key(self):
        response = self.client.post(
            '/ai/tasks/action/',
            data='{"task_key":"bad-key","action":"retry"}',
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 400)
        self.assertFalse(response.json()['success'])

    def test_task_center_requires_menu_permission(self):
        unprivileged = Admin.objects.create_user(username='task-no-permission', password='test-pass')
        self.client.force_login(unprivileged)

        response = self.client.get('/ai/tasks/')

        self.assertEqual(response.status_code, 403)
