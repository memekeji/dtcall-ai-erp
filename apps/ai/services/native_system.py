"""Fixed administrative operations using the original forms and controllers."""

from functools import partial

from django import forms
from django.forms import modelform_factory

from apps.ai.services.mcp_finance import form_schema
from apps.system.views import admin_office_views as views


def _object(properties=None, required=()):
    return {'type': 'object', 'properties': properties or {}, 'required': list(required), 'additionalProperties': False}


_ID = {'type': 'integer', 'minimum': 1}
_PATH = _object({'pk': _ID}, ('pk',))


def _form_schema(form_class):
    schema = form_schema(form_class)
    for name, field in form_class.base_fields.items():
        if isinstance(field, forms.ModelMultipleChoiceField):
            schema['properties'][name] = {'type': 'array', 'items': _ID}
        elif isinstance(field, forms.MultipleChoiceField):
            schema['properties'][name] = {'type': 'array', 'items': {'type': 'string', 'enum': [str(value) for value, _ in field.choices]}}
        if not field.required and isinstance(field, forms.ModelChoiceField):
            schema['properties'][name]['type'] = ['integer', 'null']
    return schema


def _scope(model, owner_field, user):
    return views.owned_application_queryset(user, model.objects.all(), owner_field)


OPERATIONS = {}

for _resource, _label, _view_prefix, _permission, _owner in [
    ('asset', '固定资产', 'Asset', 'asset', None),
    ('asset_category', '资产分类', 'AssetCategory', 'asset_category', None),
    ('asset_brand', '资产品牌', 'AssetBrand', 'asset_brand', None),
    ('asset_repair', '资产维修', 'AssetRepair', 'asset_repair', None),
    ('vehicle', '车辆', 'Vehicle', 'vehicle_info', None),
    ('vehicle_maintenance', '车辆维保', 'VehicleMaintenance', 'vehicle_maintenance', None),
    ('vehicle_fee', '车辆费用', 'VehicleFee', 'vehicle_fee', None),
    ('vehicle_oil', '车辆加油', 'VehicleOil', 'vehicle_oil', None),
    ('seal', '印章', 'Seal', 'seal', None),
    ('seal_application', '用印申请', 'SealApplication', 'seal_application', 'applicant'),
    ('meeting_room', '会议室', 'MeetingRoom', 'meeting_room', None),
    ('meeting_reservation', '会议预约', 'MeetingReservation', 'meeting_room', 'organizer'),
    ('document_category', '公文分类', 'DocumentCategory', 'document_category', None),
]:
    _create_view = getattr(views, _view_prefix + 'CreateView')
    _model = _create_view.model
    _form = getattr(_create_view, 'form_class', None) or modelform_factory(_model, fields=_create_view.fields)
    for _action, _verb, _permission_action in [('create', '新增', 'add'), ('update', '编辑', 'change'), ('delete', '删除', 'delete')]:
        _spec = {
            'label': _verb + _label,
            'route': f'system:admin_office:{_resource}_{_action}',
            'method': 'POST', 'read': False, 'encoding': 'form',
            'permission': f'user.{_permission_action}_{_permission}',
            'input_schema': _object() if _action == 'delete' else _form_schema(_form),
            'path_schema': _object() if _action == 'create' else _PATH,
        }
        if _action != 'delete':
            _spec['form_class'] = _form
        if _action == 'update':
            # Native update forms are merged with the locked target before validation.
            _spec['input_schema']['required'] = []
        if _action != 'create':
            _spec.update(target_model=_model._meta.label, target_key='path.pk')
            if _owner:
                _spec['queryset'] = partial(_scope, _model, _owner)
        else:
            _spec.update(target_model=_model._meta.label, result_id='data.id')
        if _resource == 'meeting_reservation':
            _spec['permission'] = 'user.apply_meeting'
        OPERATIONS[f'system.{_resource}.{_action}'] = _spec

for _resource, _action, _label, _model, _permission in [
    ('meeting_reservation', 'approve', '批准会议预约', views.MeetingReservation, 'user.change_meeting_room'),
    ('meeting_reservation', 'reject', '拒绝会议预约', views.MeetingReservation, 'user.change_meeting_room'),
    ('seal_application', 'approve', '批准用印申请', views.SealApplication, 'user.change_seal_application'),
    ('seal_application', 'reject', '拒绝用印申请', views.SealApplication, 'user.change_seal_application'),
    ('asset_repair', 'complete', '完成资产维修', views.AssetRepair, 'user.change_asset_repair'),
]:
    OPERATIONS[f'system.{_resource}.{_action}'] = {
        'label': _label, 'route': f'system:admin_office:{_resource}_{_action}',
        'method': 'POST', 'read': False, 'encoding': 'form', 'permission': _permission,
        'input_schema': _object(), 'path_schema': _PATH,
        'target_model': _model._meta.label, 'target_key': 'path.pk',
    }

for _resource, _label in [('asset_category', '资产分类'), ('asset_brand', '资产品牌')]:
    OPERATIONS[f'system.{_resource}.list'] = {
        'label': '查询' + _label, 'route': f'system:admin_office:{_resource}_data',
        'method': 'GET', 'read': True, 'permission': f'user.view_{_resource}',
        'input_schema': _object({'keyword': {'type': 'string'}, 'status': {'type': 'string', 'enum': ['0', '1']},
                                 'page': {'type': 'integer', 'minimum': 1}, 'page_size': {'type': 'integer', 'minimum': 1, 'maximum': 100}}),
        'path_schema': _object(),
    }

OPERATIONS['system.asset.generate_number'] = {
    'label': '生成建议资产编号', 'route': 'system:admin_office:asset_generate_number',
    'method': 'GET', 'read': True, 'permission': 'user.add_asset',
    'input_schema': _object(), 'path_schema': _object(),
}
