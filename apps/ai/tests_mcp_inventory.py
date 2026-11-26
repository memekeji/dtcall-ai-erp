import json
import inspect

from django.apps import apps
from django.contrib.auth.models import Permission
from django.db import transaction
from django.test import RequestFactory, TestCase
from django.urls import resolve, reverse

from apps.contract.models import Supplier
from apps.customer.models import Customer
from apps.inventory.forms import (
    InventoryCategoryForm, InventoryItemForm, WarehouseForm, WarehouseLocationForm,
)
from apps.inventory.models import (
    InventoryCategory, InventoryItem, StockIn, StockInItem, StockOut, StockOutItem,
    PurchaseOrder, PurchaseOrderItem, SalesOrder, SalesOrderItem, StockTransfer,
    StockTransferItem, Warehouse, WarehouseLocation,
)
from apps.inventory.views import (
    PurchaseOrderView, SalesOrderView, StockInView, StockOutView, StockTransferView,
)
from apps.ai.services.native_inventory import OPERATIONS, UNSUPPORTED_OPERATIONS
from apps.inventory.urls import urlpatterns as inventory_urlpatterns
from apps.user.models import Admin


class NativeInventoryCreateValidationTests(TestCase):
    def setUp(self):
        self.user = Admin.objects.create_user(username='mcp-inventory-user', password='test-pass')
        self.factory = RequestFactory()
        self.warehouse = Warehouse.objects.create(name='主仓库', code='MCP-WH-1')
        self.other_warehouse = Warehouse.objects.create(name='副仓库', code='MCP-WH-2')
        category = InventoryCategory.objects.create(name='测试分类', code='MCP-CAT')
        self.item = InventoryItem.objects.create(
            name='测试物料', code='MCP-ITEM', category=category, unit='个',
        )
        self.location = WarehouseLocation.objects.create(
            warehouse=self.warehouse, name='主库位', code='MCP-LOC-1',
        )
        self.other_location = WarehouseLocation.objects.create(
            warehouse=self.other_warehouse, name='副库位', code='MCP-LOC-2',
        )

    def post(self, path, payload):
        request = self.factory.post(
            path, data=json.dumps(payload), content_type='application/json',
        )
        request.user = self.user
        return request

    @staticmethod
    def body(response):
        return json.loads(response.content)

    def test_stock_in_forces_pending_and_recomputes_totals(self):
        response = StockInView().create(self.post('/inventory/api/stockin/', {
            'stock_in_type': 'other',
            'warehouse': self.warehouse.id,
            'status': 3,
            'total_amount': 999999,
            'total_quantity': 999999,
            'items': [{
                'item': self.item.id,
                'location': self.location.id,
                'quantity': '4',
                'unit_cost': '2.50',
                'amount': '999999',
            }],
        }))

        self.assertEqual(self.body(response)['code'], 0)
        stock_in = StockIn.objects.get()
        line = StockInItem.objects.get(stock_in=stock_in)
        self.assertEqual(stock_in.status, 1)
        self.assertEqual(stock_in.total_quantity, 4)
        self.assertEqual(stock_in.total_amount, 10)
        self.assertEqual(line.amount, 10)

    def test_stock_in_rejects_invalid_line_and_rolls_back_header(self):
        response = StockInView().create(self.post('/inventory/api/stockin/', {
            'stock_in_type': 'other',
            'warehouse': self.warehouse.id,
            'items': [{'location': self.location.id, 'quantity': '1', 'unit_cost': '2'}],
        }))

        self.assertEqual(self.body(response)['code'], 1)
        self.assertEqual(StockIn.objects.count(), 0)
        self.assertEqual(StockInItem.objects.count(), 0)

    def test_stock_in_rejects_location_from_another_warehouse(self):
        response = StockInView().create(self.post('/inventory/api/stockin/', {
            'stock_in_type': 'other',
            'warehouse': self.warehouse.id,
            'items': [{
                'item': self.item.id,
                'location': self.other_location.id,
                'quantity': '1',
                'unit_cost': '2',
            }],
        }))

        self.assertEqual(self.body(response)['code'], 1)
        self.assertEqual(StockIn.objects.count(), 0)

    def test_stock_out_forces_pending_and_recomputes_totals(self):
        response = StockOutView().create(self.post('/inventory/api/stockout/', {
            'stock_out_type': 'other',
            'warehouse': self.warehouse.id,
            'status': 3,
            'total_amount': 999999,
            'total_quantity': 999999,
            'items': [{
                'item': self.item.id,
                'location': self.location.id,
                'quantity': '3',
                'unit_cost': '4.00',
                'amount': '999999',
            }],
        }))

        self.assertEqual(self.body(response)['code'], 0)
        stock_out = StockOut.objects.get()
        line = StockOutItem.objects.get(stock_out=stock_out)
        self.assertEqual(stock_out.status, 1)
        self.assertEqual(stock_out.total_quantity, 3)
        self.assertEqual(stock_out.total_amount, 12)
        self.assertEqual(line.amount, 12)

    def test_stock_out_rejects_invalid_line_and_rolls_back_header(self):
        response = StockOutView().create(self.post('/inventory/api/stockout/', {
            'stock_out_type': 'other',
            'warehouse': self.warehouse.id,
            'items': [{'location': self.location.id, 'quantity': '1', 'unit_cost': '2'}],
        }))

        self.assertEqual(self.body(response)['code'], 1)
        self.assertEqual(StockOut.objects.count(), 0)
        self.assertEqual(StockOutItem.objects.count(), 0)

    def test_stock_out_rejects_location_from_another_warehouse(self):
        response = StockOutView().create(self.post('/inventory/api/stockout/', {
            'stock_out_type': 'other',
            'warehouse': self.warehouse.id,
            'items': [{
                'item': self.item.id,
                'location': self.other_location.id,
                'quantity': '1',
                'unit_cost': '2',
            }],
        }))

        self.assertEqual(self.body(response)['code'], 1)
        self.assertEqual(StockOut.objects.count(), 0)

    def test_order_creation_rolls_back_every_line_after_invalid_input(self):
        supplier = Supplier.objects.create(name='MCP supplier')
        customer = Customer.objects.create(name='MCP customer')
        for view, header, line_model, party_key, party in (
            (PurchaseOrderView, PurchaseOrder, PurchaseOrderItem, 'supplier_id', supplier),
            (SalesOrderView, SalesOrder, SalesOrderItem, 'customer_id', customer),
        ):
            for invalid_line in (
                {'quantity': 1, 'unit_price': 2},
                {'item_id': self.item.id, 'quantity': 'NaN', 'unit_price': 2},
                {'item_id': self.item.id, 'quantity': 1, 'unit_price': -1},
            ):
                with self.subTest(order=header.__name__, invalid_line=invalid_line):
                    response = view().create(self.post('/inventory/api/order/', {
                        party_key: party.id,
                        'items': [
                            {'item_id': self.item.id, 'quantity': 1, 'unit_price': 2},
                            invalid_line,
                        ],
                    }))
                    self.assertEqual(self.body(response)['code'], 1)
                    self.assertEqual(header.objects.count(), 0)
                    self.assertEqual(line_model.objects.count(), 0)

    def test_transfer_creation_rolls_back_after_invalid_line(self):
        response = StockTransferView().create(self.post('/inventory/api/transfer/', {
            'from_warehouse_id': self.warehouse.id,
            'to_warehouse_id': self.other_warehouse.id,
            'items': [
                {'item_id': self.item.id, 'quantity': 1, 'unit_cost': 2},
                {'quantity': 1, 'unit_cost': 2},
            ],
        }))
        self.assertEqual(self.body(response)['code'], 1)
        self.assertEqual(StockTransfer.objects.count(), 0)
        self.assertEqual(StockTransferItem.objects.count(), 0)


class InventoryOperationCatalogueTests(TestCase):
    def test_all_native_inventory_api_routes_have_an_operation(self):
        routes = set()
        for pattern in inventory_urlpatterns:
            if not getattr(pattern, 'name', None) or not (
                pattern.name.startswith('api_') or pattern.name == 'ai_inventory_forecast'
            ):
                continue
            actions = inspect.getclosurevars(inspect.unwrap(pattern.callback)).nonlocals.get('actions')
            routes.update((pattern.name, method.upper()) for method in (actions or {'get': None}))
        registered = {
            (operation['route'].split(':', 1)[1], operation['method'])
            for operation in [*OPERATIONS.values(), *UNSUPPORTED_OPERATIONS.values()]
        }
        self.assertEqual(routes, registered)

    def test_every_operation_has_strict_schemas_and_permission(self):
        for operation_id, operation in OPERATIONS.items():
            with self.subTest(operation=operation_id):
                self.assertTrue(operation.get('permission'))
                app_label, codename = operation['permission'].split('.', 1)
                self.assertTrue(Permission.objects.filter(
                    content_type__app_label=app_label, codename=codename,
                ).exists(), operation['permission'])
                self.assertEqual(operation['read'], operation['method'] == 'GET')
                self.assertEqual(operation['input_schema'].get('additionalProperties'), False)
                self.assertEqual(operation['path_schema'].get('additionalProperties'), False)
                if operation.get('target_model'):
                    self.assertIsNotNone(apps.get_model(operation['target_model']))

    def test_advertised_methods_match_native_dispatch(self):
        for operation_id, operation in OPERATIONS.items():
            with self.subTest(operation=operation_id):
                path = {key: 1 for key in operation['path_schema']['properties']}
                match = resolve(reverse(operation['route'], kwargs=path))
                actions = inspect.getclosurevars(inspect.unwrap(match.func)).nonlocals.get('actions')
                if actions is not None:
                    self.assertIn(operation['method'].lower(), actions)

    def test_master_data_schemas_match_native_forms(self):
        for kind, form_class in (
            ('warehouse', WarehouseForm), ('location', WarehouseLocationForm),
            ('category', InventoryCategoryForm), ('item', InventoryItemForm),
        ):
            form = form_class()
            required = {key for key, field in form.fields.items() if field.required}
            for action in ('create', 'update'):
                with self.subTest(kind=kind, action=action):
                    schema = OPERATIONS[f'inventory.{kind}.{action}']['input_schema']
                    self.assertEqual(set(schema['properties']), set(form.fields))
                    self.assertEqual(set(schema['required']), required if action == 'create' else set())
                    if action == 'update':
                        self.assertIs(OPERATIONS[f'inventory.{kind}.{action}']['form_class'], form_class)

    def test_unsupported_file_routes_are_not_advertised(self):
        self.assertTrue(UNSUPPORTED_OPERATIONS)
        self.assertFalse(set(UNSUPPORTED_OPERATIONS) & set(OPERATIONS))
        self.assertTrue(all(item['reason'] for item in UNSUPPORTED_OPERATIONS.values()))

    def test_master_data_mutation_uses_native_put_and_delete(self):
        from apps.ai.services.native_mcp import native_mcp_registry

        user = Admin.objects.create_superuser(username='mcp-native-inventory', password='test-pass')
        data = {'name': 'MCP warehouse', 'code': 'MCP-NATIVE', 'warehouse_type': 'main', 'status': 1}
        created = native_mcp_registry.execute(user, 'inventory.warehouse.create', {'data': data})
        self.assertTrue(created['success'], created)
        pk = created['data']['data']['id']
        updated = native_mcp_registry.execute(user, 'inventory.warehouse.update', {
            'path': {'pk': pk}, 'data': {**data, 'name': 'Updated warehouse'},
        })
        self.assertTrue(updated['success'], updated)
        self.assertEqual(Warehouse.objects.get(pk=pk).name, 'Updated warehouse')
        deleted = native_mcp_registry.execute(user, 'inventory.warehouse.delete', {'path': {'pk': pk}})
        self.assertTrue(deleted['success'], deleted)
        self.assertFalse(Warehouse.objects.filter(pk=pk).exists())

    def test_partial_master_data_edit_preserves_existing_values(self):
        from apps.ai.services.native_mcp import native_mcp_registry

        user = Admin.objects.create_superuser(username='mcp-partial-inventory', password='test-pass')
        warehouse = Warehouse.objects.create(name='Original', code='PARTIAL-WH', address='Keep address')
        with transaction.atomic():
            preview = native_mcp_registry.prepare(user, 'inventory.warehouse.update', {
                'path': {'pk': warehouse.pk}, 'data': {'name': 'Edited'},
            })
        warehouse.refresh_from_db()
        self.assertEqual(warehouse.name, 'Original')
        result = native_mcp_registry.execute(user, 'inventory.warehouse.update', preview['action_plan']['changes'])
        self.assertTrue(result['success'], result)
        warehouse.refresh_from_db()
        self.assertEqual(warehouse.name, 'Edited')
        self.assertEqual(warehouse.address, 'Keep address')
