import uuid
from unittest.mock import patch

from django.test import RequestFactory, TestCase
from django.utils import timezone

from apps.ai.models import AITask, AIWorkflow, AIWorkflowExecution
from apps.ai.services.task_center_service import TaskCenterError, task_center_service
from apps.ai.services.workflow_service import WorkflowService
from apps.user.models import Admin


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
        execution = AIWorkflowExecution.objects.create(
            workflow=self.workflow,
            created_by=self.owner,
            status='running',
            cancel_requested=True,
        )
        node = type('Node', (), {'id': uuid.uuid4()})()
        service = WorkflowService()

        with patch.object(service, '_execute_node') as execute_node:
            service._execute_node_recursive(node, execution, {}, {}, {})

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
