from __future__ import annotations

from django.utils import timezone
from django.core.exceptions import ValidationError

from apps.ai.services.module_adapters.base import AIBaseModuleAdapter
from apps.ai.services.permission_guard import AIPermissionGuard


class ProjectModuleAdapter(AIBaseModuleAdapter):
    resource = 'project'
    permission_guard = AIPermissionGuard()
    allowed_update_fields = {
        'name',
        'description',
        'status',
        'priority',
        'progress',
        'budget',
        'actual_cost',
        'start_date',
        'end_date',
    }

    def validate(self, action):
        if action.operation not in {'update', 'delete'}:
            return {'success': False, 'message': f'暂不支持项目操作: {action.operation}'}
        if not action.object_ids:
            return {'success': False, 'message': '项目操作缺少目标记录'}
        if action.operation == 'delete':
            return {'success': True}

        invalid_fields = sorted(set(action.changes.keys()) - self.allowed_update_fields)
        if invalid_fields:
            return {
                'success': False,
                'message': f'项目更新包含不允许的字段: {", ".join(invalid_fields)}',
            }
        return {'success': True}

    def preview(self, action, user):
        validation = self.validate(action)
        if not validation.get('success'):
            return validation

        permission = self._check_permission(action, user)
        if not permission['allowed']:
            return {'success': False, 'message': permission['message']}

        project = self._get_project_for_action(action.object_ids[0], user)
        if action.operation == 'update':
            try:
                values = {field: project._meta.get_field(field).clean(value, project)
                          for field, value in action.changes.items()}
            except (ValidationError, TypeError, ValueError):
                return {'success': False, 'message': '项目字段值无效，请检查状态、优先级、日期及金额'}
            if 'progress' in values and not 0 <= values['progress'] <= 100:
                return {'success': False, 'message': '项目进度必须在0到100之间'}
            start = values.get('start_date', project.start_date)
            end = values.get('end_date', project.end_date)
            if start and end and start > end:
                return {'success': False, 'message': '项目结束日期不能早于开始日期'}
        before_snapshot = {field: getattr(project, field, None)
                           for field in self.allowed_update_fields | {'delete_time'}}

        if action.operation == 'delete':
            after_snapshot = dict(before_snapshot)
            after_snapshot['delete_time'] = 'NOW'
            change_type = 'delete'
            changed_fields = ['delete_time']
        else:
            after_snapshot = dict(before_snapshot)
            after_snapshot.update(action.changes)
            change_type = 'update'
            changed_fields = sorted(action.changes.keys())

        return {
            'success': True,
            'change_set': [
                {
                    'app_label': 'project',
                    'model_name': 'Project',
                    'object_pk': str(getattr(project, 'id', action.object_ids[0])),
                    'change_type': change_type,
                    'before_snapshot': before_snapshot,
                    'after_snapshot': after_snapshot,
                    'changed_fields': changed_fields,
                }
            ],
        }

    def execute(self, action, user, operation=None):
        preview = self.preview(action, user)
        if not preview.get('success'):
            return preview

        project = self._get_project_for_action(action.object_ids[0], user)
        if action.operation == 'delete':
            project.delete_time = timezone.now()
            project.save()
            return {
                'success': True,
                'message': 'deleted',
                'change_set': preview['change_set'],
            }

        for field, value in action.changes.items():
            setattr(project, field, value)
        project.save()
        return {
            'success': True,
            'message': 'updated',
            'change_set': preview['change_set'],
        }

    def _get_project_for_action(self, project_id, user):
        from apps.project.models import Project
        from django.db.models import Q

        queryset = Project.objects.filter(delete_time__isnull=True)
        if not getattr(user, 'is_superuser', False):
            # Match ProjectEditView/ProjectDeleteView: only creator or manager may write.
            queryset = queryset.filter(Q(creator=user) | Q(manager=user))
        return queryset.get(id=project_id)

    def _check_permission(self, action, user):
        permission = {'update': 'project.change_project', 'delete': 'project.delete_project'}.get(action.operation)
        checked = self.permission_guard.check_action_permission(user, action, permission, exact_permission=True)
        return {'allowed': checked.allowed, 'message': '当前用户没有该项目操作权限' if not checked.allowed else ''}
