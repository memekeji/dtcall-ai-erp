import json
from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase, TestCase
from django.contrib.auth import get_user_model

from apps.ai.services.native_mcp import NativeMCPRegistry


class NativeContractTests(SimpleTestCase):
    def setUp(self):
        self.registry = NativeMCPRegistry()
        self.user = SimpleNamespace(is_authenticated=True, is_active=True, status=1,
                                    is_superuser=False, has_perm=lambda code: True)
        self.patch = patch('apps.ai.services.mcp_runtime.module_enabled', return_value=True)
        self.patch.start()
        self.addCleanup(self.patch.stop)

    def test_native_inputs_require_their_data_and_path_containers(self):
        from apps.ai.services.mcp_runtime import validate_input
        for name in ['inventory.stock_in.create', 'finance_expense_update']:
            with self.subTest(name=name), self.assertRaises(ValueError):
                validate_input({}, self.registry.schema(self.user, name)['input_schema'])

    def test_execute_revalidates_saved_arguments(self):
        with self.assertRaises(ValueError):
            self.registry.execute(self.user, 'inventory.warehouse.list', {'query': {'password__contains': 'x'}})

    def test_read_and_write_catalogue_matches_http_method(self):
        for item in self.registry.public_capabilities(self.user):
            operation = self.registry.get(item['resource'].removeprefix('native:'))
            method = self.registry._value(operation, 'method')
            self.assertEqual(item['intent_mode'], 'query' if method == 'GET' else 'write')

    def test_open_write_operations_have_a_confirmable_audit_target(self):
        missing = []
        for name, item in self.registry.operations.items():
            if item.get('unsupported') or self.registry._value(item, 'method') == 'GET':
                continue
            if not any(item.get(key) for key in ('target', 'target_model', 'form_class', 'result_id')):
                missing.append(name)
        self.assertEqual(missing, [])

    def test_template_read_fields_exist_on_the_native_model(self):
        from django.urls import reverse, resolve
        for item in self.registry.operations.values():
            if not item.get('read_context'):
                continue
            params = {key: 1 for key in item.get('params', {}).get('properties', {})}
            match = resolve(reverse(item['route'], kwargs=params))
            model = match.func.view_class.model
            fields = {field.attname for field in model._meta.concrete_fields}
            self.assertFalse(set(item['read_context']['fields']) - fields, item['name'])


class NativeConfirmationTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_superuser(username='native-admin', password='test')

    def test_payroll_preview_does_not_create_and_confirm_replays_once(self):
        from apps.ai.services.native_mcp import native_mcp_registry
        from apps.ai.services.operation_service import operation_service
        from apps.ai.models_operation import AIOperationChangeSet
        from apps.payroll.models import PayrollPeriod
        payload = native_mcp_registry.prepare(self.user, 'payroll.period_create', {'data': {'year': 2027, 'month': 2}})
        self.assertFalse(PayrollPeriod.objects.exists())
        operation = operation_service.create_preview_operation(self.user, None, None, None, payload)
        self.assertIsNotNone(operation)
        result = operation_service.confirm_operation(operation.id, operation.confirmation_token, self.user)
        self.assertTrue(result['success'], result)
        period = PayrollPeriod.objects.get(year=2027, month=2)
        self.assertTrue(period)
        self.assertEqual(
            list(AIOperationChangeSet.objects.filter(operation=operation).values_list('object_pk', flat=True)),
            [str(period.pk)],
        )
        self.assertFalse(operation_service.confirm_operation(operation.id, operation.confirmation_token, self.user)['success'])

    def test_native_permission_failure_never_calls_the_view(self):
        from apps.system.middleware.permission_middleware import PermissionMiddleware
        from django.test import RequestFactory
        request = RequestFactory().get('/unknown-mcp-route/')
        request.user = self.user
        with patch('apps.system.middleware.permission_middleware.resolve', side_effect=RuntimeError('broken')):
            self.assertFalse(PermissionMiddleware(lambda req: None)._has_permission(request, request.path))

    def test_partial_finance_form_retains_decimal_and_optional_fields(self):
        from apps.ai.services.native_mcp import native_mcp_registry
        from apps.ai.services.operation_service import operation_service
        from apps.finance.models import FinanceAccount
        from decimal import Decimal
        account = FinanceAccount.objects.create(name='Original', opening_balance=Decimal('123.45'), current_balance=Decimal('123.45'))
        payload = native_mcp_registry.prepare(self.user, 'finance_advanced_account_update', {'path': {'pk': account.pk}, 'data': {'name': 'Edited'}})
        operation = operation_service.create_preview_operation(self.user, None, None, None, payload)
        result = operation_service.confirm_operation(operation.id, operation.confirmation_token, self.user)
        self.assertTrue(result['success'], result)
        account.refresh_from_db()
        self.assertEqual(account.name, 'Edited')
        self.assertEqual(account.opening_balance, Decimal('123.45'))

    def test_customer_detail_uses_crm_visibility_scope(self):
        from apps.ai.services.native_mcp import native_mcp_registry
        from apps.customer.models import Customer
        from django.contrib.auth.models import Permission

        viewer = get_user_model().objects.create_user(username='native-customer-viewer', password='test')
        viewer.user_permissions.add(Permission.objects.get(
            content_type__app_label='customer', codename='view_customer'))
        customer = Customer.objects.create(name='MCP客户', belong_uid=viewer.pk, delete_time=0)
        result = native_mcp_registry.execute(
            viewer, 'customer.detail', {'path': {'pk': customer.pk}}
        )

        self.assertTrue(result['success'], result)
        self.assertEqual(result['data']['id'], customer.pk)

        hidden = Customer.objects.create(name='MCP隐藏客户', belong_uid=self.user.pk, delete_time=0)
        denied = native_mcp_registry.execute(viewer, 'customer.detail', {'path': {'pk': hidden.pk}})
        self.assertFalse(denied['success'])

    def test_dynamic_batch_inventory_refresh_is_not_public(self):
        from apps.ai.services.native_inventory import UNSUPPORTED_OPERATIONS
        from apps.ai.services.native_mcp import native_mcp_registry

        self.assertIn('inventory.alert.refresh_expiring', UNSUPPORTED_OPERATIONS)
        self.assertNotIn(
            'inventory.alert.refresh_expiring',
            {item['resource'].removeprefix('native:') for item in native_mcp_registry.public_capabilities(self.user)},
        )
