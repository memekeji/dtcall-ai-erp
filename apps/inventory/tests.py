import json

from django.test import RequestFactory, TestCase

from apps.inventory.models import (
    Inventory,
    InventoryCategory,
    InventoryItem,
    PurchaseOrder,
    SalesOrder,
    StockCheck,
    StockIn,
    StockOut,
    StockTransaction,
    StockTransfer,
    Warehouse,
)
from apps.inventory.views import (
    PurchaseOrderView,
    SalesOrderView,
    StockCheckView,
    StockInView,
    StockOutView,
    StockTransferView,
)
from apps.contract.models import Supplier
from apps.customer.models import Customer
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


class InventoryOrderAndCheckWorkflowTests(TestCase):
    def setUp(self):
        self.user = Admin.objects.create_user(
            username='inventory-order-user', password='test-pass-123',
        )
        self.warehouse = Warehouse.objects.create(name='主仓库', code='WH-MAIN')
        category = InventoryCategory.objects.create(name='成品', code='FIN')
        self.item = InventoryItem.objects.create(
            name='阀门', code='VALVE-001', category=category, unit='个', standard_cost=10,
        )
        self.supplier = Supplier.objects.create(
            name='测试供应商', code='SUP-001', contact_person='采购员', contact_phone='13800000000',
        )
        self.customer = Customer.objects.create(name='测试客户')
        self.factory = RequestFactory()

    def request(self, path, payload=None):
        request = self.factory.post(
            path, data=json.dumps(payload or {}), content_type='application/json',
        )
        request.user = self.user
        return request

    @staticmethod
    def response_data(response):
        return json.loads(response.content)

    def test_purchase_receipt_generates_stock_in_and_rolls_up_order(self):
        created = self.response_data(PurchaseOrderView().create(self.request('/inventory/api/purchase/', {
            'supplier_id': self.supplier.id,
            'warehouse_id': self.warehouse.id,
            'items': [{'item_id': self.item.id, 'quantity': '5', 'unit_price': '12'}],
        })))
        self.assertEqual(created['code'], 0)
        order = PurchaseOrder.objects.get(pk=created['data']['id'])

        checked = self.response_data(PurchaseOrderView().check(self.request('/inventory/api/purchase/check/'), order.id))
        self.assertEqual(checked['code'], 0)
        stock_in = StockIn.objects.get(pk=checked['data']['stock_in_id'])
        stock_in_item = stock_in.items.get()
        self.assertEqual(stock_in.status, 1)
        self.assertEqual(stock_in_item.purchase_order_item.purchase_order_id, order.id)
        self.assertEqual(stock_in_item.batch_number, f'{order.code}-{stock_in_item.purchase_order_item_id}')

        self.assertEqual(self.response_data(StockInView().check(self.request('/inventory/api/stockin/check/'), stock_in.id))['code'], 0)
        self.assertEqual(self.response_data(StockInView().stock_in(self.request('/inventory/api/stockin/stock/'), stock_in.id))['code'], 0)

        order.refresh_from_db()
        self.assertEqual(order.status, 4)
        self.assertEqual(order.received_quantity, 5)
        self.assertEqual(order.received_amount, 60)
        self.assertEqual(Inventory.objects.get(
            item=self.item, warehouse=self.warehouse, batch_number=stock_in_item.batch_number).quantity, 5)

    def test_sales_shipment_uses_requested_batch_and_rolls_up_order(self):
        Inventory.objects.create(
            item=self.item, warehouse=self.warehouse, batch_number='SALE-BATCH', quantity=8, unit_cost=15,
        )
        created = self.response_data(SalesOrderView().create(self.request('/inventory/api/sales/', {
            'customer_id': self.customer.id,
            'warehouse_id': self.warehouse.id,
            'items': [{
                'item_id': self.item.id, 'batch_number': 'SALE-BATCH',
                'quantity': '3', 'unit_price': '20',
            }],
        })))
        self.assertEqual(created['code'], 0)
        order = SalesOrder.objects.get(pk=created['data']['id'])

        checked = self.response_data(SalesOrderView().check(self.request('/inventory/api/sales/check/'), order.id))
        self.assertEqual(checked['code'], 0)
        stock_out = StockOut.objects.get(pk=checked['data']['stock_out_id'])
        self.assertEqual(stock_out.items.get().sales_order_item.sales_order_id, order.id)
        self.assertEqual(stock_out.items.get().batch_number, 'SALE-BATCH')

        self.assertEqual(self.response_data(StockOutView().check(self.request('/inventory/api/stockout/check/'), stock_out.id))['code'], 0)
        self.assertEqual(self.response_data(StockOutView().stock_out(self.request('/inventory/api/stockout/stock/'), stock_out.id))['code'], 0)

        order.refresh_from_db()
        stock_out.refresh_from_db()
        self.assertEqual(order.status, 4)
        self.assertEqual(order.shipped_quantity, 3)
        self.assertEqual(order.shipped_amount, 60)
        self.assertEqual(stock_out.total_amount, 45)
        self.assertEqual(Inventory.objects.get(
            item=self.item, warehouse=self.warehouse, batch_number='SALE-BATCH').quantity, 5)

    def test_sales_order_without_batch_cannot_generate_stock_out(self):
        created = self.response_data(SalesOrderView().create(self.request('/inventory/api/sales/', {
            'customer_id': self.customer.id,
            'warehouse_id': self.warehouse.id,
            'items': [{'item_id': self.item.id, 'quantity': '1', 'unit_price': '20'}],
        })))
        order = SalesOrder.objects.get(pk=created['data']['id'])
        checked = self.response_data(SalesOrderView().check(self.request('/inventory/api/sales/check/'), order.id))
        self.assertEqual(checked['code'], 1)
        self.assertFalse(StockOut.objects.filter(sales_order=order).exists())

    def test_stock_check_only_adjusts_inventory_after_approval(self):
        inventory = Inventory.objects.create(
            item=self.item, warehouse=self.warehouse, batch_number='CHECK-BATCH', quantity=8, unit_cost=10,
        )
        created = self.response_data(StockCheckView().create(self.request('/inventory/api/check/', {
            'warehouse_id': self.warehouse.id,
            'items': [{
                'item_id': self.item.id, 'batch_number': 'CHECK-BATCH',
                'actual_quantity': '5', 'unit_cost': '10',
            }],
        })))
        self.assertEqual(created['code'], 0)
        stock_check = StockCheck.objects.get(pk=created['data']['id'])
        inventory.refresh_from_db()
        self.assertEqual(stock_check.status, 2)
        self.assertEqual(inventory.quantity, 8)

        self.assertEqual(self.response_data(StockCheckView().submit(self.request('/inventory/api/check/submit/'), stock_check.id))['code'], 0)
        inventory.refresh_from_db()
        self.assertEqual(inventory.quantity, 8)

        self.assertEqual(self.response_data(StockCheckView().approve(self.request('/inventory/api/check/approve/'), stock_check.id))['code'], 0)
        stock_check.refresh_from_db()
        inventory.refresh_from_db()
        self.assertEqual(stock_check.status, 3)
        self.assertEqual(inventory.quantity, 5)
        transaction_record = StockTransaction.objects.get(
            transaction_type='check', reference_id=stock_check.id)
        self.assertEqual(transaction_record.quantity, -3)
