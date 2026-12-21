from apps.ai.services.action_contracts import AIActionRequest
from apps.ai.services.module_adapters.base import AIBaseModuleAdapter
from apps.common.custom_fields import (
    get_business_model, get_target, preview_record_values, public_record_values, save_record_values,
)
from apps.common.models import GenericCustomFieldDefinition, GenericCustomFieldRecord
import hashlib
import json


def _field_definition_version(model):
    from django.contrib.contenttypes.models import ContentType
    from apps.common.models import GenericCustomFieldDefinition
    rows = list(GenericCustomFieldDefinition.objects.filter(
        content_type=ContentType.objects.get_for_model(model),
    ).order_by('id').values(
        'id', 'key', 'name', 'field_type', 'options', 'is_required',
        'is_active', 'sort_order', 'updated_at', 'configuration',
    ))
    encoded = json.dumps(rows, sort_keys=True, default=str, separators=(',', ':')).encode()
    return hashlib.sha256(encoded).hexdigest()


class CustomFieldsModuleAdapter(AIBaseModuleAdapter):
    resource = 'custom_fields'

    def validate(self, action):
        if action.operation not in {'create', 'update'}:
            return {'success': False, 'message': f'暂不支持自定义字段操作: {action.operation}'}
        changes = action.changes or {}
        required = {'app_label', 'model', 'object_id', 'values'}
        if required - changes.keys() or set(changes) - required:
            return {'success': False, 'message': '自定义字段操作缺少业务模型、目标记录或字段值'}
        if not isinstance(changes.get('values'), dict):
            return {'success': False, 'message': '自定义字段值必须为对象'}
        return {'success': True}

    def preview(self, action: AIActionRequest, user):
        validation = self.validate(action)
        if not validation.get('success'):
            return validation
        changes = action.changes or {}
        model = get_business_model(
            user, changes.get('app_label'), changes.get('model'), action='change',
        )
        target = get_target(user, model, changes.get('object_id'), action='change')
        fields, next_values = preview_record_values(model, target, changes.get('values') or {}, user=user)
        record = GenericCustomFieldRecord.objects.filter(
            content_type__app_label=model._meta.app_label,
            content_type__model=model._meta.model_name,
            object_id=str(target.pk),
        ).first()
        if action.operation == 'create' and record:
            return {'success': False, 'message': '该记录已有自定义字段值，请重新读取后编辑'}
        if action.operation == 'update' and not record:
            return {'success': False, 'message': '字段值已不存在，请重新读取后发起写入'}
        object_pk = str(record.pk) if record else 'NEW'
        before = dict(record.values or {}) if record else {}
        relation_fields = list(GenericCustomFieldDefinition.objects.filter(
            content_type__app_label=model._meta.app_label, content_type__model=model._meta.model_name,
            field_type='relation',
        ))
        before = public_record_values(user, relation_fields, before)
        next_values = public_record_values(user, relation_fields, next_values)
        change = {
            'app_label': 'common', 'model_name': 'GenericCustomFieldRecord',
            'object_pk': object_pk, 'change_type': action.operation,
            'before_snapshot': before, 'after_snapshot': next_values,
            'changed_fields': [field.key for field in fields
                               if before.get(field.key) != next_values.get(field.key)],
        }
        context = dict(action.context or {})
        context.update({'custom_app_label': model._meta.app_label,
                        'custom_model': model._meta.model_name,
                        'custom_object_id': str(target.pk),
                        'custom_field_definitions_version': _field_definition_version(model)})
        if record and action.operation == 'update':
            from apps.ai.services.mcp_runtime import locked_record_version
            context['record_versions'] = [{
                'app_label': 'common', 'model_name': 'GenericCustomFieldRecord',
                'object_pk': str(record.pk),
                'version': locked_record_version({
                    'app_label': 'common', 'model_name': 'GenericCustomFieldRecord',
                    'object_pk': str(record.pk),
                }),
            }]
        return {'success': True, 'change_set': [change], 'normalized_context': context,
                'field_labels': {field.key: field.name for field in fields}}

    def execute(self, action: AIActionRequest, user, operation=None):
        preview = self.preview(action, user)
        if not preview.get('success'):
            return preview
        if operation is not None:
            expected = (operation.preview_payload.get('context') or {}).get('custom_field_definitions_version')
            if expected and expected != preview['normalized_context'].get('custom_field_definitions_version'):
                return {'success': False, 'message': '字段定义在预览后发生变化，请重新生成预览。'}
        changes = action.changes or {}
        model = get_business_model(user, changes['app_label'], changes['model'], action='change')
        target = get_target(user, model, changes['object_id'], action='change')
        record = save_record_values(user, model, target, changes.get('values') or {})
        snapshot = {'id': record.pk, 'content_type_id': record.content_type_id,
                    'object_id': record.object_id, 'values': preview['change_set'][0]['after_snapshot']}
        before = preview['change_set'][0]['before_snapshot']
        return {'success': True, 'message': '自定义字段已保存', 'change_set': [{
            **preview['change_set'][0], 'object_pk': str(record.pk),
            'before_snapshot': before, 'after_snapshot': snapshot,
            'changed_fields': preview['change_set'][0]['changed_fields'],
        }]}
