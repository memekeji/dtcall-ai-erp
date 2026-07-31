import json

from django.test import RequestFactory, TestCase

from apps.inventory.models import (
    Inventory,
    InventoryCategory,
    InventoryItem,
    StockTransaction,
    StockTransfer,
    Warehouse,
)
from apps.inventory.views import StockTransferView
from apps.user.models import Admin


class StockTransferWorkflowTests(TestCase):
    def setUp(self):
        self.user = Admin.objects.create_user(
            username='inventory-transfer-user',
            password='test-pass-123',
        )
        self.source_warehouse = Warehouse.objects.create(name='调出仓', code='WH-OUT')
        self.target_warehouse = Warehouse.objects.create(name='调入仓', code='WH-IN')
        category = InventoryCategory.objects.create(name='原料', code='MAT')
        self.item = InventoryItem.objects.create(
            name='轴承', code='BRG-001', category=category, unit='个',
        )
        Inventory.objects.create(
            item=self.item,
            warehouse=self.source_warehouse,
            batch_number='BATCH-001',
            quantity=10,
            unit_cost=12,
        )
        self.factory = RequestFactory()

    def request(self, payload=None):
        request = self.factory.post(
            '/inventory/api/transfer/',
            data=json.dumps(payload or {}),
            content_type='application/json',
        )
        request.user = self.user
        return request

    def test_transfer_moves_stock_between_warehouses_and_records_movements(self):
        created = json.loads(StockTransferView().create(self.request({
            'from_warehouse_id': self.source_warehouse.id,
            'to_warehouse_id': self.target_warehouse.id,
            'items': [{
                'item_id': self.item.id,
                'batch_number': 'BATCH-001',
                'quantity': '4',
                'unit_cost': '12',
            }],
        })).content)

        self.assertEqual(created['code'], 0)
        transfer = StockTransfer.objects.get(pk=created['data']['id'])
        self.assertEqual(transfer.status, 1)

        checked = json.loads(StockTransferView().check(self.request(), transfer.id).content)
        self.assertEqual(checked['code'], 0)

        executed = json.loads(StockTransferView().execute(self.request(), transfer.id).content)
        self.assertEqual(executed['code'], 0)

        source = Inventory.objects.get(item=self.item, warehouse=self.source_warehouse)
        target = Inventory.objects.get(item=self.item, warehouse=self.target_warehouse)
        transfer.refresh_from_db()
        self.assertEqual(source.quantity, 6)
        self.assertEqual(target.quantity, 4)
        self.assertEqual(transfer.status, 4)
        self.assertEqual(StockTransaction.objects.filter(reference_id=transfer.id).count(), 2)
