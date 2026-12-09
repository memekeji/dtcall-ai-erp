from django.db import transaction

from apps.ai.services.module_adapters.configured_model import ConfiguredModelModuleAdapter
from apps.ai.services.permission_guard import user_has_permission
from apps.customer.crm.permissions import customer_scope


class SalesTaskModuleAdapter(ConfiguredModelModuleAdapter):
    """复用CRM销售任务，创建时绑定当前用户可见的客户。"""
    CONFIG = {'sales_task': {
        'app_label': 'crm', 'model_name': 'SalesTask',
        'required': {'title', 'customer_id'},
        'allowed': {'title', 'description', 'customer_id', 'due_at'},
        'create_defaults': {'owner_id': lambda user: user.pk, 'created_by_id': lambda user: user.pk},
        'force_default_fields': {'owner_id', 'created_by_id'},
    }}

    def __init__(self):
        super().__init__('sales_task')

    def _permission_mapping(self):
        return {'create': 'user.add_follow_record'}

    def validate(self, action):
        if action.operation != 'create':
            return {'success': False, 'message': '销售跟进任务请在CRM业务页面维护'}
        return super().validate(action)

    @transaction.atomic
    def execute(self, action, user, operation=None):
        result = super().execute(action, user, operation=operation)
        if result.get('success'):
            from apps.crm.models import CRMAuditLog, SalesTask
            from apps.customer.crm.events import publish_event

            task_id = result['change_set'][0]['object_pk']
            task = SalesTask.objects.get(pk=task_id)
            CRMAuditLog.objects.create(actor=user, object_type='crm.sales_task', object_id=str(task.pk),
                action='sales_task_created', after_data={'customer_id': task.customer_id, 'priority': task.priority},
                source='crm.business_agent')
            publish_event(event_type='sales_task.created', aggregate_type='crm.sales_task',
                aggregate_id=str(task.pk), idempotency_key=f'sales_task.created:{task.pk}',
                payload={'task_id': task.pk, 'customer_id': task.customer_id})
        return result

    def _check_permission(self, action, user):
        from apps.ai.services.mcp_runtime import active_user, module_enabled
        return {'allowed': active_user(user) and module_enabled('customer') and user_has_permission(user, 'user.add_follow_record'),
                'message': '当前用户没有创建客户跟进任务的权限'}

    def _normalize_payload(self, changes, user, partial):
        result = super()._normalize_payload(changes, user, partial)
        if result['success']:
            payload = result['payload']
            if not customer_scope(user).filter(pk=payload.get('customer_id')).exists():
                return {'success': False, 'message': '客户不存在或不在当前用户数据权限范围内'}
            if not str(payload.get('title', '')).strip() or len(payload.get('title', '')) > 255:
                return {'success': False, 'message': '任务标题不能为空且不能超过255字'}
        return result

    def _build_change_set(self, object_pk, before, after, change_type):
        item = super()._build_change_set(object_pk, before, after, change_type)
        item['after_snapshot'] = self._snapshot_dict(after) if after is not None else None
        item['is_rollback_supported'] = False
        return item
