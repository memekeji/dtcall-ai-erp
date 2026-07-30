from dataclasses import dataclass
from datetime import datetime
from typing import Any

from django.db import transaction
from django.utils import timezone

from apps.ai.models import AITask, AIWorkflowExecution
from apps.ai.services.ai_analysis_service import AIAnalysisService
from apps.ai.services.workflow_service import WorkflowService


class TaskCenterError(ValueError):
    pass


@dataclass(slots=True)
class TaskCenterRow:
    key: str
    source: str
    source_label: str
    title: str
    task_type: str
    task_type_label: str
    status: str
    status_label: str
    user_name: str
    created_at: datetime | None
    started_at: datetime | None
    completed_at: datetime | None
    duration_seconds: int | None
    retry_count: int
    error_message: str
    can_retry: bool
    can_cancel: bool
    detail_url: str


class TaskCenterService:
    RETRYABLE_BUSINESS_TYPES = {
        'customer_analysis',
        'meeting_minutes',
        'project_risk',
        'expense_audit',
    }

    def list_rows(self, user, *, status='', source='', keyword=''):
        rows = []
        if source in {'', 'business'}:
            tasks = AITask.objects.select_related('user')
            if not user.is_superuser:
                tasks = tasks.filter(user=user)
            if status:
                tasks = tasks.filter(status=status)
            for task in tasks:
                rows.append(self._business_row(task))

        if source in {'', 'workflow'}:
            executions = AIWorkflowExecution.objects.select_related('workflow', 'created_by')
            if not user.is_superuser:
                executions = executions.filter(created_by=user)
            if status:
                executions = executions.filter(status=status)
            for execution in executions:
                rows.append(self._workflow_row(execution))

        normalized_keyword = str(keyword or '').strip().lower()
        if normalized_keyword:
            rows = [
                row for row in rows
                if normalized_keyword in f'{row.title} {row.task_type_label} {row.user_name} {row.error_message}'.lower()
            ]
        return sorted(rows, key=lambda row: row.created_at or timezone.make_aware(datetime.min), reverse=True)

    def get_row(self, key, user):
        source, raw_id = self._parse_key(key)
        if source == 'business':
            task = AITask.objects.select_related('user', 'parent_task').filter(pk=raw_id).first()
            if not task or (not user.is_superuser and task.user_id != user.pk):
                raise TaskCenterError('任务不存在或无权访问')
            return self._business_row(task), task

        execution = AIWorkflowExecution.objects.select_related(
            'workflow', 'created_by', 'parent_execution'
        ).prefetch_related('node_executions').filter(pk=raw_id).first()
        if not execution or (not user.is_superuser and execution.created_by_id != user.pk):
            raise TaskCenterError('任务不存在或无权访问')
        return self._workflow_row(execution), execution

    @transaction.atomic
    def cancel(self, key, user):
        _row, obj = self.get_row(key, user)
        if obj.status not in {'pending', 'running'}:
            raise TaskCenterError('当前状态不能取消')
        obj.cancel_requested = True
        update_fields = ['cancel_requested']
        if obj.status == 'pending':
            obj.status = 'cancelled'
            obj.completed_at = timezone.now()
            update_fields.extend(['status', 'completed_at'])
        obj.save(update_fields=update_fields)
        return obj

    def retry(self, key, user):
        source, _raw_id = self._parse_key(key)
        _row, obj = self.get_row(key, user)
        if obj.status not in {'failed', 'cancelled'}:
            raise TaskCenterError('仅失败或已取消的任务可以重试')
        if source == 'workflow':
            execution = WorkflowService().execute_workflow(obj.workflow_id, user, obj.input_data or {})
            execution.parent_execution = obj
            execution.retry_count = obj.retry_count + 1
            execution.save(update_fields=['parent_execution', 'retry_count'])
            return execution
        return self._retry_business_task(obj, user)

    def _retry_business_task(self, task, user):
        if task.task_type not in self.RETRYABLE_BUSINESS_TYPES:
            raise TaskCenterError('该任务缺少可安全重放的输入，不能重试')
        params = dict(task.task_params or {})
        common = {
            'user': user,
            'parent_task': task,
            'retry_count': task.retry_count + 1,
        }
        dispatch = {
            'customer_analysis': (AIAnalysisService.analyze_customer, 'customer_id'),
            'meeting_minutes': (AIAnalysisService.generate_meeting_minutes, 'meeting_id'),
            'project_risk': (AIAnalysisService.assess_project_risk, 'project_id'),
            'expense_audit': (AIAnalysisService.audit_expense, 'expense_id'),
        }
        handler, required_param = dispatch[task.task_type]
        if not params.get(required_param):
            raise TaskCenterError('原任务缺少必要参数，不能重试')
        result = handler(**common, **{required_param: params[required_param]})
        if not result.get('success') or not result.get('task_id'):
            raise TaskCenterError(result.get('error') or '任务重试失败')
        return AITask.objects.get(pk=result['task_id'])

    @staticmethod
    def _parse_key(key):
        parts = str(key or '').split(':', 1)
        if len(parts) != 2 or parts[0] not in {'business', 'workflow'} or not parts[1]:
            raise TaskCenterError('任务标识无效')
        return parts[0], parts[1]

    def _business_row(self, task):
        return TaskCenterRow(
            key=f'business:{task.pk}',
            source='business',
            source_label='业务AI任务',
            title=task.get_task_type_display(),
            task_type=task.task_type,
            task_type_label=task.get_task_type_display(),
            status=task.status,
            status_label=task.get_status_display(),
            user_name=self._user_name(task.user),
            created_at=task.created_at,
            started_at=task.started_at,
            completed_at=task.completed_at,
            duration_seconds=self._duration(task.started_at, task.completed_at),
            retry_count=task.retry_count,
            error_message=task.error_message or '',
            can_retry=task.status in {'failed', 'cancelled'} and task.task_type in self.RETRYABLE_BUSINESS_TYPES,
            can_cancel=task.status in {'pending', 'running'},
            detail_url=f'/ai/tasks/business/{task.pk}/',
        )

    def _workflow_row(self, execution):
        return TaskCenterRow(
            key=f'workflow:{execution.pk}',
            source='workflow',
            source_label='工作流执行',
            title=execution.workflow.name,
            task_type='workflow_execution',
            task_type_label='工作流执行',
            status=execution.status,
            status_label=execution.get_status_display(),
            user_name=self._user_name(execution.created_by),
            created_at=execution.created_at,
            started_at=execution.started_at,
            completed_at=execution.completed_at,
            duration_seconds=self._duration(execution.started_at, execution.completed_at),
            retry_count=execution.retry_count,
            error_message=execution.error_message or '',
            can_retry=execution.status in {'failed', 'cancelled'},
            can_cancel=execution.status in {'pending', 'running'},
            detail_url=f'/ai/tasks/workflow/{execution.pk}/',
        )

    @staticmethod
    def _duration(started_at, completed_at):
        if not started_at:
            return None
        end = completed_at or timezone.now()
        return max(0, int((end - started_at).total_seconds()))

    @staticmethod
    def _user_name(user):
        if not user:
            return '-'
        return user.name or user.username


task_center_service = TaskCenterService()
