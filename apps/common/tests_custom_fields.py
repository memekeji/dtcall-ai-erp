from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection
from django.test import RequestFactory, TestCase
from django.test.utils import CaptureQueriesContext

from apps.common.custom_fields import (
    add_custom_fields_to_form, get_list_custom_field_data, get_record_values, get_target,
    save_definition, save_record_values, scoped_queryset,
)
from apps.common.models import GenericCustomFieldDefinition, GenericCustomFieldRecord
from apps.customer.forms import CustomerForm
from apps.customer.models import Customer


User = get_user_model()


class GenericCustomFieldTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='custom-field-user', password='pass')
        self.other = User.objects.create_user(username='custom-field-other', password='pass')
        content_type = ContentType.objects.get_for_model(Customer)
        self.definition = GenericCustomFieldDefinition.objects.create(
            content_type=content_type, key='renewal_date', name='续费日期', field_type='date',
            is_required=True, created_by=self.user,
        )
        self.owned = Customer.objects.create(name='字段可见客户', belong_uid=self.user.pk)
        self.hidden = Customer.objects.create(name='字段范围外客户', belong_uid=self.other.pk)
        permission = Permission.objects.get(content_type__app_label='customer', codename='view_customer')
        change = Permission.objects.get(content_type__app_label='customer', codename='change_customer')
        add = Permission.objects.get(content_type__app_label='customer', codename='add_customer')
        self.user.user_permissions.add(permission, change, add)

    def test_regular_editor_can_read_and_save_values_only_in_visible_scope(self):
        visible = get_target(self.user, Customer, self.owned.pk)
        saved = save_record_values(self.user, Customer, visible, {'renewal_date': '2027-01-15'})
        self.assertEqual(saved.values, {'renewal_date': '2027-01-15'})
        self.assertEqual(scoped_queryset(self.user, Customer).count(), 1)
        with self.assertRaises(PermissionDenied):
            get_target(self.user, Customer, self.hidden.pk)

    def test_invalid_required_date_does_not_write_a_record(self):
        with self.assertRaises(ValidationError):
            save_record_values(self.user, Customer, self.owned, {'renewal_date': 'tomorrow'})
        self.assertFalse(GenericCustomFieldRecord.objects.exists())

    def test_dynamic_fields_are_added_to_existing_model_form(self):
        form = CustomerForm()
        fields = add_custom_fields_to_form(form, Customer, user=self.user, action='view')
        self.assertEqual([field.key for field in fields], ['renewal_date'])
        self.assertIn('custom_field_renewal_date', form.fields)

    def test_customer_create_form_renders_generic_fields(self):
        from apps.customer.views import CustomerCreateView

        request = RequestFactory().get('/customer/create/')
        request.user = self.user
        response = CustomerCreateView.as_view()(request)
        response.render()
        self.assertContains(response, 'custom_field_renewal_date')

    def test_custom_field_schema_and_preview_are_available_to_ai_without_write(self):
        from apps.ai.services.mcp_runtime import ProjectMCPRuntime

        runtime = ProjectMCPRuntime()
        schema = runtime.call_tool(self.user, 'custom_fields_schema', {
            'app_label': 'customer', 'model': 'customer',
        })
        self.assertEqual(schema['fields'][0]['key'], 'renewal_date')
        preview = runtime.call_tool(self.user, 'custom_fields_prepare', {
            'app_label': 'customer', 'model': 'customer', 'object_id': self.owned.pk,
            'values': {'renewal_date': '2027-01-15'},
        })
        self.assertTrue(preview['requires_confirmation'])
        self.assertFalse(GenericCustomFieldRecord.objects.exists())
        self.assertEqual(preview['action_plan']['context']['custom_object_id'], str(self.owned.pk))

    def test_custom_field_write_capability_has_catalog_id_and_adapter_contract(self):
        from types import SimpleNamespace
        from apps.ai.services.action_contracts import AIActionRequest
        from apps.ai.services.action_gateway import AIActionGateway
        from apps.ai.services.mcp_runtime import ProjectMCPRuntime

        admin = SimpleNamespace(is_authenticated=True, is_active=True, status=1,
                                is_superuser=True, username='custom-field-admin')
        capability = next(item for item in ProjectMCPRuntime().capabilities(admin)
                          if item['resource'] == 'custom_fields')
        self.assertEqual(capability['id'], 'write.custom_fields.update')
        action = AIActionRequest(
            resource='custom_fields', operation='update', object_ids=[self.owned.pk],
            changes={'app_label': 'customer', 'model': 'customer',
                     'object_id': self.owned.pk, 'values': {'renewal_date': '2027-06-01'}},
        )
        result = AIActionGateway().get_adapter('custom_fields').validate(action)
        self.assertTrue(result['success'], result)

    def test_custom_field_batch_preview_is_confirmable_without_writing(self):
        from apps.ai.services.mcp_runtime import ProjectMCPRuntime

        second = Customer.objects.create(name='字段批量客户', belong_uid=self.user.pk)
        result = ProjectMCPRuntime().call_tool(self.user, 'custom_fields_batch_prepare', {
            'app_label': 'customer', 'model': 'customer',
            'object_ids': [self.owned.pk, second.pk],
            'values': {'renewal_date': '2027-02-01'},
        })
        self.assertTrue(result['success'], result)
        self.assertTrue(result['requires_confirmation'])
        self.assertEqual(result['task']['batch_items'][0]['key'], '1')
        self.assertFalse(GenericCustomFieldRecord.objects.exists())

    def test_ai_preview_confirmation_writes_values_after_rechecking_scope(self):
        from unittest.mock import patch
        from apps.ai.services.mcp_runtime import ProjectMCPRuntime
        from apps.ai.services.operation_service import operation_service

        payload = ProjectMCPRuntime().call_tool(self.user, 'custom_fields_prepare', {
            'app_label': 'customer', 'model': 'customer', 'object_id': self.owned.pk,
            'values': {'renewal_date': '2027-04-15'},
        })
        operation = operation_service.create_preview_operation(self.user, None, None, None, payload)
        with patch('apps.ai.services.mcp_runtime.module_enabled', return_value=True):
            result = operation_service.confirm_operation(
                operation.pk, operation.confirmation_token, self.user,
            )
        self.assertTrue(result['success'], result)
        self.assertEqual(GenericCustomFieldRecord.objects.get().values['renewal_date'], '2027-04-15')

    def test_ai_confirmation_rejects_field_definition_changed_after_preview(self):
        from unittest.mock import patch
        from apps.ai.services.mcp_runtime import ProjectMCPRuntime
        from apps.ai.services.operation_service import operation_service

        payload = ProjectMCPRuntime().call_tool(self.user, 'custom_fields_prepare', {
            'app_label': 'customer', 'model': 'customer', 'object_id': self.owned.pk,
            'values': {'renewal_date': '2027-04-16'},
        })
        operation = operation_service.create_preview_operation(self.user, None, None, None, payload)
        GenericCustomFieldDefinition.objects.filter(pk=self.definition.pk).update(name='修改后的续费日期')
        with patch('apps.ai.services.mcp_runtime.module_enabled', return_value=True):
            result = operation_service.confirm_operation(
                operation.pk, operation.confirmation_token, self.user,
            )
        self.assertFalse(result['success'])
        self.assertIn('字段定义', result['message'])
        self.assertFalse(GenericCustomFieldRecord.objects.exists())

    def test_ai_custom_field_batch_confirmation_writes_only_selected_rows(self):
        from unittest.mock import patch
        from apps.ai.services.mcp_runtime import ProjectMCPRuntime
        from apps.ai.services.operation_service import operation_service

        second = Customer.objects.create(name='批量待确认客户', belong_uid=self.user.pk)
        payload = ProjectMCPRuntime().call_tool(self.user, 'custom_fields_batch_prepare', {
            'app_label': 'customer', 'model': 'customer',
            'object_ids': [self.owned.pk, second.pk],
            'values': {'renewal_date': '2027-05-01'},
        })
        operation = operation_service.create_preview_operation(self.user, None, None, None, payload)
        with patch('apps.ai.services.mcp_runtime.module_enabled', return_value=True):
            result = operation_service.confirm_operation(
                operation.pk, operation.confirmation_token, self.user, selected_keys=['2'],
            )
        self.assertTrue(result['success'], result)
        self.assertEqual(GenericCustomFieldRecord.objects.count(), 1)
        self.assertEqual(GenericCustomFieldRecord.objects.get().object_id, str(second.pk))

    def test_regular_editor_can_save_values_over_api_without_definition_admin(self):
        from django.test import RequestFactory
        from apps.common.views import custom_field_api
        request = RequestFactory().post('/common/custom-fields/api/', data={
            'action': 'save_values', 'app_label': 'customer', 'model': 'customer',
            'object_id': self.owned.pk, 'values': {'renewal_date': '2027-03-01'},
        }, content_type='application/json')
        request.user = self.user
        response = custom_field_api(request)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(GenericCustomFieldRecord.objects.get().values['renewal_date'], '2027-03-01')

    def test_workspace_route_requires_field_admin_permission(self):
        from apps.system.middleware.permission_middleware import PermissionMiddleware
        from django.contrib.auth.models import Permission

        self.user.user_permissions.add(Permission.objects.get(
            content_type__app_label='user', codename='manage_custom_fields',
        ))
        middleware = PermissionMiddleware(lambda request: None)
        request = RequestFactory().get('/common/custom-fields/')
        request.user = self.user
        self.assertTrue(middleware._has_permission(request, request.path))

    def test_workspace_view_renders_for_field_manager(self):
        from django.contrib.auth.models import Permission
        from apps.common.views import custom_field_workspace

        self.user.user_permissions.add(Permission.objects.get(
            content_type__app_label='user', codename='manage_custom_fields',
        ))
        request = RequestFactory().get('/common/custom-fields/?embedded=1')
        request.user = self.user

        response = custom_field_workspace(request)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '通用自定义字段')
        self.assertNotContains(response, 'id="addCustomField" disabled')
        self.assertContains(response, 'id="definitionModule"')

    def test_definitions_can_be_created_and_listed_without_a_record(self):
        from apps.common.views import custom_field_api

        self.user.user_permissions.add(Permission.objects.get(
            content_type__app_label='user', codename='manage_custom_fields',
        ))
        request = RequestFactory().post('/common/custom-fields/api/', {
            'action': 'create_definition', 'app_label': 'customer', 'model': 'customer',
            'name': '推荐客户', 'key': 'referrer', 'field_type': 'relation',
            'configuration': {'app_label': 'customer', 'model': 'customer'}, 'is_list_display': True,
        }, content_type='application/json')
        request.user = self.user
        self.assertEqual(custom_field_api(request).status_code, 200)
        request = RequestFactory().get('/common/custom-fields/api/', {
            'action': 'fields', 'app_label': 'customer', 'model': 'customer',
        })
        request.user = self.user
        self.assertContains(custom_field_api(request), '"referrer"')

    def test_relation_visibility_is_rechecked_and_target_cannot_be_reassigned(self):
        from apps.common.views import _custom_field_data

        model = {'app_label': 'customer', 'model': 'customer'}
        payload = {'name': '推荐客户', 'key': 'referrer', 'field_type': 'relation',
                   'configuration': model, 'is_list_display': True}
        relation = save_definition(self.user, Customer, payload)
        visible = Customer.objects.create(name='推荐客户A', belong_uid=self.user.pk)
        submitted = {'renewal_date': '2027-01-15', 'referrer': visible.pk}
        record = save_record_values(self.user, Customer, self.owned, submitted)
        self.assertEqual(record.values['referrer'], str(visible.pk))
        self.assertEqual(get_list_custom_field_data(self.user, Customer, [self.owned])[1][str(self.owned.pk)],
                         {'referrer': '推荐客户A'})
        with self.assertRaises(PermissionDenied):
            save_record_values(self.user, Customer, self.owned, {'referrer': self.hidden.pk})
        visible.belong_uid = self.other.pk
        visible.save(update_fields=['belong_uid'])
        self.assertNotIn('referrer', _custom_field_data(Customer, self.owned, self.user)['values'])
        self.assertEqual(get_list_custom_field_data(self.user, Customer, [self.owned])[1][str(self.owned.pk)],
                         {'referrer': ''})
        with self.assertRaises(ValidationError):
            save_definition(self.user, Customer, {**payload, 'field_type': 'text'}, field_id=relation.pk)

    def test_formula_tracks_operand_changes_in_records_and_lists(self):
        for key in ('quantity', 'unit_price'):
            save_definition(self.user, Customer, {'name': key, 'key': key, 'field_type': 'number'})
        settings = {'left': 'custom:quantity', 'operator': '*', 'right': 'custom:unit_price'}
        payload = {'name': '总价', 'key': 'total', 'field_type': 'formula',
                   'configuration': settings, 'is_required': True, 'is_list_display': True}
        formula = save_definition(self.user, Customer, payload)
        self.assertFalse(formula.is_required)
        record = save_record_values(self.user, Customer, self.owned,
                                    {'renewal_date': '2027-01-15', 'quantity': 3, 'unit_price': '1.25'})
        self.assertNotIn('total', record.values)
        self.assertEqual(get_record_values(Customer, self.owned)[1]['total'], '3.75')
        save_record_values(self.user, Customer, self.owned, {'quantity': 4})
        self.assertEqual(get_list_custom_field_data(self.user, Customer, [self.owned])[1][str(self.owned.pk)],
                         {'total': '5'})
        with self.assertRaises(ValidationError):
            save_record_values(self.user, Customer, self.owned, {'total': 100})
        with self.assertRaises(ValidationError):
            save_definition(self.user, Customer, {
                **payload, 'configuration': {**settings, 'left': 'custom:total'},
            }, field_id=formula.pk)
        save_definition(self.user, Customer, {
            **payload, 'configuration': {**settings, 'operator': '/'},
        }, field_id=formula.pk)
        save_record_values(self.user, Customer, self.owned, {'unit_price': 0})
        self.assertEqual(get_record_values(Customer, self.owned)[1]['total'], '')

    def test_formula_expression_uses_native_and_custom_numeric_fields(self):
        save_definition(self.user, Customer, {'name': '数量', 'key': 'quantity', 'field_type': 'number'})
        self.owned.ai_score = 3
        self.owned.save(update_fields=['ai_score'])
        formula = save_definition(self.user, Customer, {
            'name': '复杂金额', 'key': 'complex_total', 'field_type': 'formula',
            'configuration': {'expression': 'ai_score * 2 + abs(quantity - 5) if ai_score > 2 else 0'},
        })
        self.assertEqual(formula.configuration['expression'], 'ai_score * 2 + abs(quantity - 5) if ai_score > 2 else 0')
        save_record_values(self.user, Customer, self.owned, {'renewal_date': '2027-01-15', 'quantity': 3})
        self.assertEqual(get_record_values(Customer, self.owned)[1]['complex_total'], '8')
        with self.assertRaises(ValidationError):
            save_definition(self.user, Customer, {
                'name': '非法', 'key': 'unsafe_formula', 'field_type': 'formula',
                'configuration': {'expression': 'quantity.__class__'},
            })

    def test_regular_editor_cannot_change_field_definitions(self):
        from django.test import RequestFactory
        from apps.common.views import custom_field_api
        request = RequestFactory().post('/common/custom-fields/api/', data={
            'action': 'create_definition', 'app_label': 'customer', 'model': 'customer',
            'key': 'other_value', 'name': '其他值', 'field_type': 'text', 'options': [],
        }, content_type='application/json')
        request.user = self.user
        response = custom_field_api(request)
        self.assertEqual(response.status_code, 403)
        self.assertFalse(GenericCustomFieldDefinition.objects.filter(key='other_value').exists())

    def test_list_values_are_loaded_in_constant_queries(self):
        self.definition.is_required = False
        self.definition.is_list_display = True
        self.definition.save(update_fields=['is_required', 'is_list_display', 'updated_at'])
        additional = [Customer.objects.create(name=f'列表扩展客户{index}', belong_uid=self.user.pk)
                      for index in range(8)]
        get_list_custom_field_data(self.user, Customer, [self.owned])
        query_counts = []
        for objects in ([self.owned, *additional[:1]], [self.owned, *additional]):
            with CaptureQueriesContext(connection) as captured:
                fields, values = get_list_custom_field_data(self.user, Customer, objects)
            self.assertEqual(fields[0].key, 'renewal_date')
            self.assertEqual(len(values), len(objects))
            query_counts.append(len(captured.captured_queries))
        self.assertEqual(query_counts, [3, 3])

    def test_generic_list_column_matches_its_payload_key_and_scope(self):
        from apps.common.views_utils import generic_list_view
        import json

        self.definition.is_list_display = True
        self.definition.save(update_fields=['is_list_display'])
        save_record_values(self.user, Customer, self.owned, {'renewal_date': '2027-01-15'})
        request = RequestFactory().get('/list/', HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        request.user = self.user
        data = json.loads(generic_list_view(request, Customer, 'common/_base_list.html').content)
        key = data['custom_fields'][0]['key']
        rows = {row['id']: row for row in data['data']}
        self.assertEqual(rows[self.owned.pk][key], '2027-01-15')
        self.assertNotIn(key, rows[self.hidden.pk])
