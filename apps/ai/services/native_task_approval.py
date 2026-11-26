"""Task and approval MCP operations backed by the existing JSON endpoints."""

from django.db.models import Q

from apps.project.models import Task, WorkHour
from apps.approval.models import Approval


def _object(properties=None, required=()):
    return {
        'type': 'object',
        'properties': properties or {},
        'required': list(required),
        'additionalProperties': False,
    }


ID = {'type': 'integer', 'minimum': 1}
TEXT = {'type': 'string', 'maxLength': 4000}
PAGE = {
    'page': {'type': 'integer', 'minimum': 1, 'maximum': 100000},
    'limit': {'type': 'integer', 'minimum': 1, 'maximum': 100},
}


def _task_scope(user):
    queryset = Task.objects.filter(delete_time__isnull=True)
    if getattr(user, 'is_superuser', False):
        return queryset
    return queryset.filter(
        Q(creator=user) | Q(assignee=user) | Q(participants=user) |
        Q(project__creator=user) | Q(project__manager=user) |
        Q(project__members=user)
    ).distinct()


def _task_delete_scope(user):
    queryset = Task.objects.filter(delete_time__isnull=True)
    if getattr(user, 'is_superuser', False):
        return queryset
    return queryset.filter(Q(creator=user) | Q(project__creator=user)).distinct()


def _workhour_scope(user):
    queryset = WorkHour.objects.all()
    if getattr(user, 'is_superuser', False):
        return queryset
    return queryset.filter(
        Q(user=user) | Q(task__assignee=user) | Q(task__creator=user) |
        Q(task__project__manager=user)
    ).distinct()


def _workhour_delete_scope(user):
    queryset = WorkHour.objects.all()
    if getattr(user, 'is_superuser', False):
        return queryset
    return queryset.filter(Q(user=user) | Q(task__creator=user) |
                           Q(task__project__creator=user)).distinct()


def _approval_action_scope(user):
    queryset = Approval.objects.filter(status__in=(0, 1))
    if getattr(user, 'is_superuser', False):
        return queryset
    return queryset.filter(Q(applicant_id=getattr(user, 'pk', 0)) |
                           Q(tasks__handler_id=getattr(user, 'pk', 0))).distinct()


TASK_FIELDS = {
    'title': TEXT,
    'description': TEXT,
    'project_id': ID,
    'assignee_id': ID,
    'start_date': {'type': 'string', 'maxLength': 20},
    'end_date': {'type': 'string', 'maxLength': 20},
    'estimated_hours': {'type': ['number', 'string'], 'minimum': 0},
    'priority': {'type': 'integer', 'minimum': 1, 'maximum': 4},
    'status': {'type': 'integer', 'minimum': 0, 'maximum': 1},
    'progress': {'type': 'integer', 'minimum': 0, 'maximum': 100},
    'participant_ids': {'type': 'string', 'maxLength': 2000},
}
TASK_CREATE_SCHEMA = _object(TASK_FIELDS, ('title', 'start_date', 'end_date'))
TASK_UPDATE_SCHEMA = _object(TASK_FIELDS, ('title', 'start_date', 'end_date'))
WORKHOUR_FIELDS = {
    'task_id': ID,
    'user_id': ID,
    'work_date': {'type': 'string', 'maxLength': 20},
    'hours': {'type': ['number', 'string'], 'exclusiveMinimum': 0},
    'description': TEXT,
}
WORKHOUR_SCHEMA = _object(WORKHOUR_FIELDS, ('task_id', 'work_date', 'hours'))


OPERATIONS = {
    'task.list': {
        'label': '查询任务列表', 'route': 'task:task_datalist', 'method': 'GET',
        'read': True, 'permission': 'project.view_task', 'input_schema': _object({**PAGE,
            'status': {'type': 'string', 'maxLength': 20},
            'priority': {'type': 'string', 'maxLength': 20},
            'project_id': ID, 'assignee_id': ID, 'keywords': TEXT,
            'tab': {'type': 'string', 'enum': ['0', '1', '2', '3', '4']},
        }), 'path_schema': _object(),
    },
    'task.detail': {
        'label': '查询任务详情', 'route': 'task:task_detail', 'method': 'GET',
        'read': True, 'permission': 'project.view_task',
        'input_schema': _object(), 'path_schema': _object({'task_id': ID}, ('task_id',)),
    },
    'task.create': {
        'label': '新增任务', 'route': 'task:task_add', 'method': 'POST',
        'read': False, 'encoding': 'form', 'permission': 'project.add_task',
        'input_schema': TASK_CREATE_SCHEMA, 'path_schema': _object(),
        'target_model': 'project.Task', 'result_id': 'data.id',
    },
    'task.update': {
        'label': '编辑任务', 'route': 'task:task_edit', 'method': 'POST',
        'read': False, 'encoding': 'form', 'permission': 'project.change_task',
        'input_schema': TASK_UPDATE_SCHEMA,
        'path_schema': _object({'task_id': ID}, ('task_id',)),
        'target': ('project', 'Task', 'task_id'), 'queryset': _task_scope,
    },
    'task.delete': {
        'label': '删除任务', 'route': 'task:task_delete', 'method': 'POST',
        'read': False, 'encoding': 'form', 'permission': 'project.delete_task',
        'input_schema': _object(),
        'path_schema': _object({'task_id': ID}, ('task_id',)),
        'target': ('project', 'Task', 'task_id'), 'queryset': _task_delete_scope,
    },
    'task.workhour.list': {
        'label': '查询工时记录', 'route': 'task:workhour_datalist', 'method': 'GET',
        'read': True, 'permission': 'project.view_workhour', 'input_schema': _object({**PAGE,
            'user_id': ID, 'task_id': ID,
            'start_date': {'type': 'string', 'maxLength': 20},
            'end_date': {'type': 'string', 'maxLength': 20},
        }), 'path_schema': _object(),
    },
    'task.workhour.create': {
        'label': '新增工时记录', 'route': 'task:workhour_add', 'method': 'POST',
        'read': False, 'encoding': 'form', 'permission': 'project.add_workhour',
        'input_schema': WORKHOUR_SCHEMA, 'path_schema': _object(),
        'target_model': 'project.WorkHour', 'result_id': 'data.id',
    },
    'task.workhour.update': {
        'label': '编辑工时记录', 'route': 'task:workhour_edit', 'method': 'POST',
        'read': False, 'encoding': 'form', 'permission': 'project.change_workhour',
        'input_schema': WORKHOUR_SCHEMA,
        'path_schema': _object({'workhour_id': ID}, ('workhour_id',)),
        'target': ('project', 'WorkHour', 'workhour_id'), 'queryset': _workhour_scope,
    },
    'task.workhour.delete': {
        'label': '删除工时记录', 'route': 'task:workhour_delete', 'method': 'POST',
        'read': False, 'encoding': 'form', 'permission': 'project.delete_workhour',
        'input_schema': _object(),
        'path_schema': _object({'workhour_id': ID}, ('workhour_id',)),
        'target': ('project', 'WorkHour', 'workhour_id'), 'queryset': _workhour_delete_scope,
    },
    'task.workhour.stats': {
        'label': '查询工时统计', 'route': 'task:workhour_stats', 'method': 'GET',
        'read': True, 'permission': 'project.view_workhour', 'input_schema': _object({
            'type': {'type': 'string', 'enum': ['overview', 'by_user', 'by_task']},
            'start_date': {'type': 'string', 'maxLength': 20},
            'end_date': {'type': 'string', 'maxLength': 20},
            'user_id': ID, 'project_id': ID,
        }), 'path_schema': _object(),
    },
    'approval.my_list': {
        'label': '查询我的审批', 'route': 'approval:my_approval_list', 'method': 'GET',
        'read': True, 'permission': 'approval.view_approval',
        'input_schema': _object(PAGE), 'path_schema': _object(),
    },
    'approval.pending_list': {
        'label': '查询待我审批', 'route': 'approval:get_pending_approvals', 'method': 'GET',
        'read': True, 'permission': 'approval.view_approval',
        'input_schema': _object(), 'path_schema': _object(),
    },
    'approval.available_flows': {
        'label': '查询可发起审批流程', 'route': 'approval:get_available_flows', 'method': 'GET',
        'read': True, 'permission': 'approval.view_approvalflow',
        'input_schema': _object(), 'path_schema': _object(),
    },
    'approval.action': {
        'label': '处理审批', 'route': 'approval:approval_action', 'method': 'POST',
        'read': False, 'encoding': 'json', 'permission': 'approval.change_approvalrecord',
        'input_schema': _object({
            'action': {'type': 'string', 'enum': [
                'approve', 'execute', 'external_approve', 'reject', 'cancel',
                'withdraw', 'urge', 'force_end', 'timeout', 'delegate', 'return',
                'transfer', 'add_before', 'add_after',
            ]},
            'comment': TEXT, 'delegate_to': ID, 'transfer_to': ID,
            'return_target': {'type': 'string', 'maxLength': 50},
            'add_sign_user': ID,
        }, ('action',)),
        'path_schema': _object({'pk': ID}, ('pk',)),
        'target': ('approval', 'Approval', 'pk'),
        'queryset': _approval_action_scope,
    },
}


__all__ = ['OPERATIONS']
