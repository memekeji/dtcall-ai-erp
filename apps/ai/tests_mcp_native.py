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
            if not (item.get('target') or item.get('target_model') and
                    (item.get('target_key') or item.get('result_id'))):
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

    def test_native_class_permissions_take_precedence_over_url_guessing(self):
        from apps.system.middleware.permission_middleware import PermissionMiddleware

        middleware = PermissionMiddleware(lambda request: None)
        for name in ['finance_expense_list', 'finance_expense_create', 'marketing.campaigns', 'customer.detail']:
            with self.subTest(operation=name):
                item = self.registry.get(name)
                args = {'path': {'pk': 1}} if name == 'customer.detail' else {}
                request, _ = self.registry._request(self.user, item, args)
                request.user = SimpleNamespace(is_superuser=False,
                    has_perm=lambda code: code == item['permission'])
                with patch('apps.system.context_processors.get_permission_from_src') as guess:
                    self.assertTrue(middleware._has_permission(request, request.path))
                    guess.assert_not_called()
                request.user.has_perm = lambda code: False
                self.assertFalse(middleware._has_permission(request, request.path))

    def test_native_routes_and_declared_permissions_match_the_catalogue(self):
        from apps.finance.views import get_advanced_config

        checked = 0
        for name, item in self.registry.operations.items():
            if item.get('unsupported'):
                continue
            with self.subTest(operation=name):
                schema = self.registry._input_schema(item)
                args = {'path': {key: field.get('const', 1)
                    for key, field in schema['properties']['path']['properties'].items()}}
                request, match = self.registry._request(self.user, item, args)
                self.assertEqual(match.view_name, item['route'])
                view = getattr(match.func, 'view_class', None)
                declared = getattr(match.func, 'permission_required', None)
                if declared is None:
                    declared = getattr(view, 'permission_required', None)
                if name.startswith('finance_advanced_'):
                    action = name.rsplit('_', 1)[-1]
                    key = {'list': 'permission', 'create': 'add_permission',
                           'update': 'change_permission', 'delete': 'delete_permission'}[action]
                    declared = get_advanced_config(match.kwargs['module'])[key]
                # Campaign POST requires the class read permission plus its explicit create check.
                if name == 'marketing.campaign_create':
                    self.assertEqual(declared, 'marketing.view_marketingcampaign')
                    self.assertEqual(item['permission'], 'marketing.add_marketingcampaign')
                elif declared:
                    self.assertIn(item['permission'], [declared] if isinstance(declared, str) else declared)
                    checked += 1
        self.assertGreater(checked, 100)

    def test_task_and_approval_gap_routes_are_explicitly_catalogued(self):
        from django.urls import resolve, reverse

        expected = {
            'task.list': ('task:task_datalist', 'project.view_task', False),
            'task.create': ('task:task_add', 'project.add_task', True),
            'task.update': ('task:task_edit', 'project.change_task', True),
            'task.workhour.list': ('task:workhour_datalist', 'project.view_workhour', False),
            'task.workhour.stats': ('task:workhour_stats', 'project.view_workhour', False),
            'approval.my_list': ('approval:my_approval_list', 'approval.view_approval', False),
            'approval.pending_list': ('approval:get_pending_approvals', 'approval.view_approval', False),
            'approval.available_flows': ('approval:get_available_flows', 'approval.view_approvalflow', False),
            'approval.action': ('approval:approval_action', 'approval.change_approvalrecord', True),
        }
        for name, (route, permission, write) in expected.items():
            with self.subTest(operation=name):
                item = self.registry.get(name)
                self.assertEqual(item['route'], route)
                self.assertEqual(item['permission'], permission)
                self.assertEqual(item['method'] != 'GET', write)
                kwargs = {key: 1 for key in item.get('path_schema', {}).get('properties', {})}
                self.assertEqual(resolve(reverse(route, kwargs=kwargs)).view_name, route)
        for name in ('task.update', 'task.delete', 'task.workhour.update',
                     'task.workhour.delete', 'approval.action'):
            self.assertIn('target', self.registry.get(name))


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

    def test_form_creations_preview_and_audit_the_persisted_target(self):
        from apps.ai.services.native_mcp import native_mcp_registry
        from apps.ai.services.operation_service import operation_service
        from apps.ai.models_operation import AIOperationChangeSet
        from apps.finance.models import Expense
        from apps.hrbp.models import JobPosition
        from apps.system.models import DocumentCategory
        from apps.department.models import Department

        department = Department.objects.create(name='Audit department', code='AUDIT')
        for name, model, data in [
            ('finance_expense_create', Expense, {'code': 'AUDIT-EXPENSE', 'subject_id': 0,
             'project_id': 0, 'cost': 12.5, 'income_month': 202611, 'file_ids': '[]'}),
            ('hrbp.position_create', JobPosition, {'title': 'Audit position', 'status': 'draft',
             'department': department.pk, 'work_type': 'full_time', 'location': 'Office',
             'description': 'Audit description', 'requirements': 'Audit requirements',
             'responsibilities': 'Audit responsibilities', 'headcount': 1}),
            ('system.document_category.create', DocumentCategory, {'name': 'Audit category', 'code': 'AUDIT'}),
        ]:
            with self.subTest(operation=name):
                payload = native_mcp_registry.prepare(self.user, name, {'data': data})
                self.assertFalse(model.objects.exists())
                self.assertEqual(payload['change_set'][0]['object_pk'], 'NEW')
                operation = operation_service.create_preview_operation(self.user, None, None, None, payload)
                result = operation_service.confirm_operation(operation.id, operation.confirmation_token, self.user)
                self.assertTrue(result['success'], result)
                target = model.objects.get()
                change = AIOperationChangeSet.objects.get(operation=operation)
                self.assertEqual(change.app_label, model._meta.app_label)
                self.assertEqual(change.model_name, model.__name__)
                self.assertEqual(change.object_pk, str(target.pk))
                self.assertEqual(change.change_type, 'create')

    def test_failed_or_unauditable_native_write_rolls_back(self):
        from django.http import JsonResponse
        from apps.ai.services.native_mcp import native_mcp_registry
        from apps.payroll.models import PayrollPeriod

        for response_data in [{'code': 1, 'msg': 'Rejected'}, {'code': 0}, []]:
            with self.subTest(response=response_data):
                def view(request):
                    PayrollPeriod.objects.create(year=2027, month=3)
                    return JsonResponse(response_data, safe=False)

                match = SimpleNamespace(func=view, args=(), kwargs={})
                with patch.object(native_mcp_registry, '_request', return_value=(object(), match)), \
                        patch.object(native_mcp_registry, '_check_native_middleware'):
                    result = native_mcp_registry.execute(self.user, 'payroll.period_create', {
                        'data': {'year': 2027, 'month': 3},
                    })
                self.assertFalse(result['success'], result)
                self.assertFalse(PayrollPeriod.objects.exists())

    def test_native_update_and_post_delete_audit_actual_snapshots(self):
        from apps.ai.services.native_mcp import native_mcp_registry
        from apps.finance.models import Expense

        target = Expense.objects.create(admin_id=self.user.pk, code='AUDIT-BEFORE', cost=5, file_ids='[]')
        result = native_mcp_registry.execute(self.user, 'finance_expense_update', {
            'path': {'pk': target.pk}, 'data': {'cost': 9},
        })
        self.assertTrue(result['success'], result)
        change = result['change_set'][0]
        self.assertEqual(change['before_snapshot']['cost'], 5)
        self.assertEqual(change['after_snapshot']['cost'], 9)
        self.assertEqual(change['change_type'], 'update')
        result = native_mcp_registry.execute(self.user, 'finance_expense_delete', {'data': {'id': target.pk}})
        self.assertTrue(result['success'], result)
        self.assertEqual(result['change_set'][0]['object_pk'], str(target.pk))
        self.assertEqual(result['change_set'][0]['change_type'], 'delete')
        self.assertEqual(result['change_set'][0]['after_snapshot'], {})

    def test_file_lifecycle_audit_never_exposes_storage_or_extracted_content(self):
        from apps.ai.services.native_mcp import native_mcp_registry
        from apps.disk.models import DiskFile

        target = DiskFile.objects.create(name='audit.txt', original_name='audit.txt',
            file_path='private/audit.txt', file_size=9, owner=self.user, ai_content_text='private content')
        result = native_mcp_registry.execute(self.user, 'disk.file.delete', {'path': {'file_id': target.pk}})
        self.assertTrue(result['success'], result)
        audit = json.dumps(result['change_set'], default=str)
        self.assertNotIn('private/audit.txt', audit)
        self.assertNotIn('private content', audit)
        self.assertNotIn('file_path', audit)
        self.assertNotIn('ai_content_text', audit)
