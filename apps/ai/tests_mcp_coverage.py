import json
from io import StringIO
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import SimpleTestCase, override_settings
from django.urls import include, path

from apps.ai.management.commands.mcp_coverage import native_mcp_registry, project_mcp_runtime


def business_view(request):
    raise AssertionError('The coverage audit must never execute a business view')


business_view.__module__ = 'apps.inventory.views'


def external_view(request):
    raise AssertionError('The coverage audit must never execute a third party view')


external_view.__module__ = 'third_party.views'


urlpatterns = [
    path('inventory/', include(([
        path('api/items/', business_view, name='items'),
        path('items/', business_view, name='item_page'),
        path('api/upload/', business_view, name='upload'),
        path('unnamed/', business_view),
    ], 'inventory'), namespace='inventory')),
    path('external/', external_view, name='external'),
]


@override_settings(ROOT_URLCONF=__name__)
class MCPCoverageCommandTests(SimpleTestCase):
    def setUp(self):
        operations = {
            'inventory.items': {
                'label': '查询物料', 'route': 'inventory:items', 'method': 'GET',
                'permission': 'inventory.view_inventoryitem',
            },
            'inventory.items_create': {
                'route': 'inventory:items', 'method': 'POST', 'permission': 'inventory.add_inventoryitem',
            },
            'inventory.upload': {
                'route': 'inventory:upload', 'method': 'POST',
                'permission': 'inventory.add_inventoryitem', 'unsupported': '需要附件传输',
            },
            'inventory.missing': {'route': 'inventory:missing', 'method': 'GET'},
        }
        self.registry_patch = patch.object(native_mcp_registry, 'operations', operations)
        self.registry_patch.start()
        self.addCleanup(self.registry_patch.stop)
        self.capability_patch = patch.object(project_mcp_runtime, 'capabilities', return_value=[
            {'id': 'native.items', 'resource': 'native:inventory.items', 'intent_mode': 'query'},
            {'id': 'inventory.list', 'resource': 'inventory', 'module': '库存',
             'intent_mode': 'query', 'operations': ['list', 'count'],
             'permission_code': 'inventory.view_inventory', 'execution_mode': 'query'},
        ])
        self.capabilities = self.capability_patch.start()
        self.addCleanup(self.capability_patch.stop)

    def test_json_reports_exact_native_mappings_and_keeps_pages_unmapped(self):
        output = StringIO()
        call_command('mcp_coverage', format='json', stdout=output)
        report = json.loads(output.getvalue())

        self.assertEqual(report['summary']['named_business_routes'], 3)
        self.assertEqual(report['summary']['native_registered_operations'], 4)
        self.assertEqual(report['summary']['native_available_operations'], 1)
        self.assertEqual(report['summary']['native_mapped_routes'], 1)
        self.assertEqual(report['summary']['generic_capabilities'], 1)
        self.assertEqual(report['native_mapped_routes'][0]['registered_methods'], ['GET', 'POST'])
        self.assertEqual(report['native_mapped_routes'][0]['available_operations'], ['inventory.items'])
        self.assertEqual({row['name'] for row in report['unmapped_routes']}, {
            'inventory:item_page', 'inventory:upload',
        })
        self.assertEqual(report['unresolved_native_operations'], ['inventory.missing'])
        self.assertEqual(report['scope']['mode'], 'configured_superuser')
        audit_user = self.capabilities.call_args.args[0]
        self.assertIsNone(audit_user.pk)

    def test_text_explains_that_generic_capabilities_need_manual_comparison(self):
        output = StringIO()
        call_command('mcp_coverage', stdout=output)
        text = output.getvalue()
        self.assertIn('未映射路由不等于一定不支持', text)
        self.assertIn('通用 adapter 的资源能力需要与业务路由人工对照', text)
        self.assertIn('inventory:item_page', text)
        self.assertIn('未开放: 需要附件传输', text)

    def test_user_option_passes_the_real_identity_to_runtime(self):
        user = get_user_model()(pk=42, username='scoped-user')
        output = StringIO()
        with patch.object(get_user_model().objects, 'get', return_value=user) as lookup:
            call_command('mcp_coverage', user_id=42, format='json', stdout=output)
        lookup.assert_called_once_with(pk=42)
        self.assertIs(self.capabilities.call_args.args[0], user)
        self.assertEqual(json.loads(output.getvalue())['scope']['mode'], 'user')

    def test_explicitly_unsupported_operations_are_audited_but_not_exposed(self):
        from apps.ai.services.native_inventory import UNSUPPORTED_OPERATIONS as inventory_unsupported
        from apps.ai.services.mcp_finance import EXCLUSIONS as finance_exclusions
        from apps.ai.services.native_collaboration import UNSUPPORTED_OPERATIONS as collaboration_unsupported
        from apps.ai.services.native_mcp import NativeMCPRegistry

        registry = NativeMCPRegistry()

        for name in (*inventory_unsupported, *finance_exclusions, *collaboration_unsupported):
            self.assertIn(name, registry.operations)
            self.assertTrue(registry.operations[name]['unsupported'])
        with patch('apps.ai.services.mcp_runtime.module_enabled', return_value=True):
            available = registry.public_capabilities(
                get_user_model()(username='audit', is_superuser=True, is_active=True, status=1))
        available_names = {item['resource'].removeprefix('native:') for item in available}
        self.assertTrue(available_names.isdisjoint((*inventory_unsupported, *finance_exclusions, *collaboration_unsupported)))
