import json
from datetime import datetime, timedelta

from django.contrib.auth.models import AnonymousUser
from django.contrib.auth.models import Group
from django.core.management import call_command
from django.test import RequestFactory, TestCase
from django.test.utils import CaptureQueriesContext
from django.db import connection
from django.utils import timezone

from apps.inventory.models import (
    InventoryCostAdjustment,
    InventoryAccountingProfile,
    InventoryAlert,
    Inventory,
    InventoryCategory,
    InventoryItem,
    PurchaseOrder,
    PurchaseOrderItem,
    SalesOrder,
    SalesOrderItem,
    StockCheck,
    StockIn,
    StockInItem,
    StockOut,
    StockTransaction,
    StockTransfer,
    Warehouse,
    WarehouseFeeRule,
    LogisticsChargeBill,
    FrameworkSettlement,
    ContractDeposit,
    QualityClaim,
    CargoLoan,
    CargoRepurchase,
)
from apps.inventory.forms import WarehouseForm
from apps.inventory.views import (
    InventoryAlertView,
    InventoryCostAdjustmentView,
    InventoryReportView,
    InventoryView,
    PurchaseOrderView,
    PurchaseReturnView,
    SalesReturnView,
    SalesOrderView,
    StockCheckView,
    StockInView,
    StockOutView,
    StockTransferView,
    WarehouseView,
    FulfillmentView,
    LogisticsChargeBillView,
)
from apps.contract.models import Supplier
from apps.customer.models import Customer
from apps.finance.models import ChartOfAccount, LedgerVoucher
from apps.finance.models import CustomerBalanceAccount, CustomerBalanceEntry
from apps.message.models import Message
from apps.inventory.fulfillment import (
    create_logistics_charge_bill,
    create_framework_settlement,
    approve_framework_settlement,
    create_repurchase,
    release_contract_deposit,
    settle_quality_claim,
    register_cargo_loan_return,
)
from apps.user.models import Admin


class WarehouseFormTests(TestCase):
    def test_warehouse_capacity_uses_model_default_when_omitted(self):
        form = WarehouseForm(data={
            'name': '默认容量仓库',
            'code': 'WH-DEFAULT-CAPACITY',
            'warehouse_type': 'main',
            'status': 1,
        })

        self.assertTrue(form.is_valid(), form.errors)
        warehouse = form.save()
        self.assertEqual(warehouse.capacity, 0)


class WarehouseStorageAlertCommandTests(TestCase):
    def test_command_estimates_storage_fee_and_notifies_once(self):
        user = Admin.objects.create_user(username='warehouse-manager', password='pass')
        warehouse = Warehouse.objects.create(name='黄埔仓', code='WH-HUANGPU', manager=user)
        category = InventoryCategory.objects.create(name='仓储预警分类', code='STORAGE-ALERT')
        item = InventoryItem.objects.create(name='原料', code='STORAGE-ITEM', category=category, unit='吨')
        today = timezone.now().date()
        arrived_at = datetime.combine(today - timedelta(days=5), datetime.min.time())
        stock_in = StockIn.objects.create(
            code='STORAGE-IN-001', stock_in_type='purchase', warehouse=warehouse,
            status=3, stock_time=arrived_at,
        )
        StockInItem.objects.create(
            stock_in=stock_in, item=item, batch_number='STORAGE-BATCH', quantity=4,
        )
        Inventory.objects.create(
            item=item, warehouse=warehouse, batch_number='STORAGE-BATCH', quantity=4,
        )
        WarehouseFeeRule.objects.create(
            warehouse=warehouse, fee_type='storage', free_days=2, unit_price=2,
            effective_from=today - timedelta(days=30),
        )

        call_command('scan_warehouse_storage', '--as-of', today.isoformat(), stdout=None)
        call_command('scan_warehouse_storage', '--as-of', today.isoformat(), stdout=None)

        alert = InventoryAlert.objects.get(alert_type='storage_overdue')
        self.assertEqual(alert.threshold_value, 32)
        self.assertEqual(alert.current_quantity, 4)
        self.assertEqual(Message.objects.filter(
            related_object_type='inventory_alert', related_object_id=alert.id,
        ).count(), 1)

    def test_warehouse_api_requires_login(self):
        request = RequestFactory().get('/inventory/api/warehouse/')
        request.user = AnonymousUser()
        response = WarehouseView.as_view({'get': 'list'})(request)

        self.assertEqual(response.status_code, 302)
        self.assertIn('/user/login/', response.url)

    def test_inventory_api_returns_layui_table_payload(self):
        user = Admin.objects.create_user(
            username='inventory-list-user', password='test-pass-123',
        )
        warehouse = Warehouse.objects.create(name='库存查询仓', code='WH-LIST')
        item = InventoryItem.objects.create(name='库存查询物料', code='ITEM-LIST')
        Inventory.objects.create(item=item, warehouse=warehouse, quantity=3, unit_cost=2)
        request = RequestFactory().get('/inventory/api/inventory/')
        request.user = user

        response = InventoryView.as_view({'get': 'list'})(request)
        payload = json.loads(response.content)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(payload['code'], 0)
        self.assertEqual(payload['count'], 1)
        self.assertEqual(payload['data'][0]['item_code'], 'ITEM-LIST')

    def test_inventory_api_exposes_login_protected_fee_rules_for_selected_period(self):
        from apps.inventory.views import WarehouseFeeRuleView

        user = Admin.objects.create_user(
            username='inventory-fee-rule-user', password='test-pass-123',
        )
        warehouse = Warehouse.objects.create(name='收费查询仓', code='WH-FEE-LOOKUP')
        today = timezone.now().date()
        current = WarehouseFeeRule.objects.create(
            warehouse=warehouse, fee_type='storage', free_days=3, unit_price=5,
            effective_from=today - timedelta(days=10),
        )
        WarehouseFeeRule.objects.create(
            warehouse=warehouse, fee_type='stacking', free_days=0, unit_price=8,
            effective_from=today - timedelta(days=40), effective_to=today - timedelta(days=20),
        )
        request = RequestFactory().get(
            f'/inventory/api/warehouse/{warehouse.id}/fee-rules/',
            {'start_date': today.isoformat(), 'end_date': today.isoformat()},
        )
        request.user = user

        response = WarehouseFeeRuleView.as_view({'get': 'list'})(request, pk=warehouse.id)
        payload = json.loads(response.content)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(payload['count'], 1)
        self.assertEqual(payload['data'][0]['id'], current.id)
        self.assertEqual(payload['data'][0]['free_days'], 3)
        self.assertEqual(payload['data'][0]['unit_price'], '5.0000')

    def test_inventory_fee_rule_api_rejects_invalid_date_ranges_and_requires_login(self):
        from apps.inventory.views import WarehouseFeeRuleView

        warehouse = Warehouse.objects.create(name='权限收费仓', code='WH-FEE-AUTH')
        anonymous = RequestFactory().get('/inventory/api/warehouse/1/fee-rules/')
        anonymous.user = AnonymousUser()
        response = WarehouseFeeRuleView.as_view({'get': 'list'})(anonymous, pk=warehouse.id)
        self.assertEqual(response.status_code, 302)

        user = Admin.objects.create_user(
            username='inventory-fee-rule-invalid-user', password='test-pass-123',
        )
        invalid = RequestFactory().get(
            '/inventory/api/warehouse/1/fee-rules/',
            {'start_date': '2026-02-31', 'end_date': '2026-01-01'},
        )
        invalid.user = user
        response = WarehouseFeeRuleView.as_view({'get': 'list'})(invalid, pk=warehouse.id)
        self.assertEqual(response.status_code, 400)


class SpecialTradeFulfillmentTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.user = Admin.objects.create_user(username='special-trade-user', password='test-pass-123')
        self.warehouse = Warehouse.objects.create(name='特殊业务仓', code='WH-SPECIAL')
        self.item = InventoryItem.objects.create(name='特殊业务物料', code='ITEM-SPECIAL', unit='吨')
        self.supplier = Supplier.objects.create(name='特殊业务供应商', code='SUP-SPECIAL')
        self.customer = Customer.objects.create(name='特殊业务客户', belong_uid=self.user.id)
        self.purchase = PurchaseOrder.objects.create(
            code='PO-SPECIAL', order_type='blanket', supplier=self.supplier,
            warehouse=self.warehouse, order_date=timezone.now().date(), creator=self.user,
            total_quantity=10, total_amount=1000,
        )
        self.purchase_item = PurchaseOrderItem.objects.create(
            purchase_order=self.purchase, item=self.item, quantity=10, unit_price=0,
        )
        self.sales = SalesOrder.objects.create(
            code='SO-SPECIAL', customer=self.customer, warehouse=self.warehouse,
            order_date=timezone.now().date(), creator=self.user, total_quantity=10,
        )
        self.sales_item = SalesOrderItem.objects.create(
            sales_order=self.sales, item=self.item, quantity=10, unit_price=120,
        )

    def test_storage_bill_uses_free_days_and_configured_rate(self):
        WarehouseFeeRule.objects.create(
            warehouse=self.warehouse, fee_type='storage', free_days=2, unit_price=5,
            effective_from=timezone.now().date() - timedelta(days=10),
        )
        bill = create_logistics_charge_bill(
            warehouse=self.warehouse, fee_type='storage',
            period_start=timezone.now().date() - timedelta(days=4),
            period_end=timezone.now().date(), quantity=3, customer=self.customer,
        )
        self.assertEqual(bill.billable_days, 3)
        self.assertEqual(bill.amount, 45)

    def test_logistics_charge_api_resolves_related_ids(self):
        WarehouseFeeRule.objects.create(
            warehouse=self.warehouse, fee_type='storage', free_days=2, unit_price=5,
            effective_from=timezone.now().date() - timedelta(days=10),
        )
        request = RequestFactory().post(
            '/inventory/api/fulfillment/logistics-charge/',
            data=json.dumps({
                'warehouse_id': self.warehouse.id,
                'fee_type': 'storage',
                'period_start': (timezone.now().date() - timedelta(days=4)).isoformat(),
                'period_end': timezone.now().date().isoformat(),
                'quantity': '3',
                'customer_id': self.customer.id,
                'sales_order_id': self.sales.id,
            }),
            content_type='application/json',
        )
        request.user = self.user
        response = FulfillmentView.as_view({'post': 'create_logistics_charge'})(request)
        payload = json.loads(response.content)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(payload['code'], 0, payload)
        bill = LogisticsChargeBill.objects.get(pk=payload['data']['id'])
        self.assertEqual(bill.customer_id, self.customer.id)
        self.assertEqual(bill.sales_order_id, self.sales.id)

    def test_logistics_charge_list_filters_summarizes_and_exports(self):
        today = timezone.now().date()
        rule = WarehouseFeeRule.objects.create(
            warehouse=self.warehouse, fee_type='storage', free_days=0, unit_price=5,
            effective_from=today - timedelta(days=10),
        )
        first = create_logistics_charge_bill(
            warehouse=self.warehouse, fee_type=rule.fee_type,
            period_start=today - timedelta(days=2), period_end=today,
            quantity=2, customer=self.customer, sales_order=self.sales,
        )
        first.status = 'confirmed'
        first.save(update_fields=['status'])
        other_warehouse = Warehouse.objects.create(name='另一结算仓', code='WH-OTHER')
        WarehouseFeeRule.objects.create(
            warehouse=other_warehouse, fee_type='stacking', free_days=0, unit_price=9,
            effective_from=today - timedelta(days=10),
        )
        create_logistics_charge_bill(
            warehouse=other_warehouse, fee_type='stacking',
            period_start=today - timedelta(days=1), period_end=today,
            quantity=1,
        )

        request = self.factory.get(
            '/inventory/api/fulfillment/logistics-charges/',
            {'warehouse_id': self.warehouse.id, 'page': 1, 'limit': 20},
        )
        request.user = self.user
        response = LogisticsChargeBillView.as_view({'get': 'list'})(request)
        payload = json.loads(response.content)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(payload['count'], 1)
        self.assertEqual(payload['data'][0]['id'], first.id)
        self.assertEqual(payload['summary']['total_amount'], '30')
        self.assertEqual(payload['summary']['by_fee_type'][0]['fee_type'], 'storage')
        self.assertEqual(payload['summary']['by_fee_type'][0]['fee_type_display'], '仓储费')

        export_request = self.factory.get(
            '/inventory/api/fulfillment/logistics-charges/export/',
            {'start_date': (today - timedelta(days=3)).isoformat(), 'end_date': today.isoformat()},
        )
        export_request.user = self.user
        export_response = LogisticsChargeBillView.as_view({'get': 'export'})(export_request)
        self.assertEqual(export_response.status_code, 200)
        self.assertIn('text/csv', export_response['Content-Type'])
        self.assertIn('LCB-', export_response.content.decode('utf-8-sig'))

        invalid_request = self.factory.get(
            '/inventory/api/fulfillment/logistics-charges/', {'start_date': 'bad-date'}
        )
        invalid_request.user = self.user
        invalid_response = LogisticsChargeBillView.as_view({'get': 'list'})(invalid_request)
        self.assertEqual(invalid_response.status_code, 200)
        self.assertEqual(json.loads(invalid_response.content)['code'], 1)

        invalid_id_request = self.factory.get(
            '/inventory/api/fulfillment/logistics-charges/', {'warehouse_id': 'invalid'}
        )
        invalid_id_request.user = self.user
        invalid_id_response = LogisticsChargeBillView.as_view({'get': 'list'})(invalid_id_request)
        self.assertEqual(json.loads(invalid_id_response.content)['code'], 1)

        formula_request = self.factory.get('/inventory/api/fulfillment/logistics-charges/export/')
        formula_request.user = self.user
        first.customer.name = '=HYPERLINK("https://invalid.example")'
        first.customer.save(update_fields=['name'])
        formula_response = LogisticsChargeBillView.as_view({'get': 'export'})(formula_request)
        self.assertIn("'=HYPERLINK", formula_response.content.decode('utf-8-sig'))

    def test_logistics_charge_page_is_linked_and_requires_login(self):
        anonymous_response = self.client.get('/inventory/logistics-charges/')
        self.assertEqual(anonymous_response.status_code, 302)
        page_user = Admin.objects.create_superuser(
            username='inventory-charge-page-admin', password='test-pass-123',
            email='inventory-charge-page@example.com',
        )
        self.client.force_login(page_user)
        page_response = self.client.get('/inventory/logistics-charges/')
        self.assertEqual(page_response.status_code, 200)
        self.assertContains(page_response, '物流费用管理')
        self.assertContains(page_response, '送货单费用导入与确认')
        self.assertContains(page_response, '销售订单号')

    def test_framework_settlement_derives_cost_and_approved_value(self):
        settlement = create_framework_settlement(
            purchase_order=self.purchase, settlement_date=timezone.now().date(),
            actual_quantity=10, payment_amount=1000, market_unit_price=120,
            created_by=self.user,
        )
        self.assertEqual(settlement.derived_unit_price, 100)
        self.assertEqual(settlement.difference_amount, 200)
        approve_framework_settlement(settlement, self.user)
        self.purchase_item.refresh_from_db()
        settlement.refresh_from_db()
        self.assertEqual(self.purchase_item.unit_cost, 100)
        self.assertEqual(settlement.status, 'approved')

    def test_repurchase_posts_signed_customer_balance_without_new_purchase_order(self):
        repurchase = create_repurchase(
            sales_order=self.sales, item=self.item, quantity=2,
            repurchase_unit_price=100, created_by=self.user,
        )
        account = CustomerBalanceAccount.objects.get(customer=self.customer)
        entry = CustomerBalanceEntry.objects.get(pk=repurchase.balance_entry_id)
        self.assertEqual(repurchase.difference_amount, 40)
        self.assertEqual(account.balance, 40)
        self.assertEqual(entry.entry_type, 'credit')
        self.assertFalse(PurchaseOrder.objects.filter(code=repurchase.code).exists())

    def test_deposit_release_is_idempotent_for_same_execution_ratio(self):
        deposit = ContractDeposit.objects.create(
            sales_order=self.sales, amount=1000, release_ratio=20,
        )
        deposit, first = release_contract_deposit(deposit, 50)
        deposit, second = release_contract_deposit(deposit, 50)
        self.assertEqual(first, 100)
        self.assertEqual(second, 0)
        self.assertEqual(deposit.released_amount, 100)
        self.assertEqual(deposit.status, 'partially_released')

    def test_quality_claim_and_cargo_loan_close_with_quantity_guards(self):
        claim = QualityClaim.objects.create(
            code='CLM-SPECIAL', sales_order=self.sales, item=self.item,
            claim_type='shortage', quantity=1, amount=20, description='短少一吨',
        )
        settle_quality_claim(claim, self.user)
        claim.refresh_from_db()
        self.assertEqual(claim.status, 'settled')
        loan = CargoLoan.objects.create(
            code='LOAN-SPECIAL', item=self.item, borrower='下游客户', quantity=5,
            due_date=timezone.now().date() + timedelta(days=7),
        )
        register_cargo_loan_return(loan, 2)
        loan.refresh_from_db()
        self.assertEqual(loan.status, 'partial')
        with self.assertRaises(Exception):
            register_cargo_loan_return(loan, 4)


class InventoryListPerformanceTests(TestCase):
    def setUp(self):
        self.user = Admin.objects.create_user(
            username='inventory-pagination-user', password='test-pass-123',
        )
        self.factory = RequestFactory()
        self.warehouse = Warehouse.objects.create(name='分页测试仓', code='WH-PAGE')
        self.category = InventoryCategory.objects.create(name='分页分类', code='CAT-PAGE')
        self.item = InventoryItem.objects.create(
            name='分页物料', code='ITEM-PAGE', category=self.category, unit='个',
        )
        Inventory.objects.bulk_create([
            Inventory(
                item=self.item,
                warehouse=self.warehouse,
                batch_number=f'BATCH-{index:03d}',
                quantity=3,
                unit_cost=2,
                total_cost=6,
            )
            for index in range(25)
        ])

    def get_inventory_list(self, query_string=''):
        request = self.factory.get(f'/inventory/api/inventory/{query_string}')
        request.user = self.user
        response = InventoryView.as_view({'get': 'list'})(request)
        return json.loads(response.content)

    def test_inventory_list_returns_requested_page_and_full_filtered_totals(self):
        payload = self.get_inventory_list('?page=2&limit=10')

        self.assertEqual(payload['code'], 0)
        self.assertEqual(payload['count'], 25)
        self.assertEqual(len(payload['data']), 10)
        self.assertEqual(payload['total']['total_quantity'], '75')
        self.assertEqual(payload['total']['total_value'], '150')

    def test_inventory_list_uses_safe_defaults_for_invalid_pagination(self):
        payload = self.get_inventory_list('?page=invalid&limit=invalid')

        self.assertEqual(payload['count'], 25)
        self.assertEqual(len(payload['data']), 20)

    def test_inventory_list_reads_category_without_per_row_queries(self):
        request = self.factory.get('/inventory/api/inventory/?page=1&limit=20')
        request.user = self.user

        with CaptureQueriesContext(connection) as queries:
            response = InventoryView.as_view({'get': 'list'})(request)

        self.assertEqual(response.status_code, 200)
        self.assertLessEqual(len(queries), 3)

    def test_transaction_report_returns_layui_page_for_table_requests(self):
        StockTransaction.objects.create(
            transaction_type='stock_in',
            transaction_code='TXN-PAGE-001',
            item=self.item,
            warehouse=self.warehouse,
            quantity=3,
            unit_cost=2,
            total_cost=6,
            before_quantity=0,
            after_quantity=3,
            operator=self.user,
        )
        request = self.factory.get('/inventory/api/report/transaction/?page=1&limit=10')
        request.user = self.user

        response = InventoryReportView().transaction(request)
        payload = json.loads(response.content)

        self.assertEqual(payload['code'], 0)
        self.assertEqual(payload['count'], 1)
        self.assertEqual(payload['data'][0]['transaction_code'], 'TXN-PAGE-001')
        self.assertEqual(payload['data'][0]['operator_name'], self.user.name)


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

    def test_pending_transfer_can_be_cancelled_without_moving_inventory(self):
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
        transfer = StockTransfer.objects.get(pk=created['data']['id'])

        cancelled = json.loads(
            StockTransferView().cancel(self.request(), transfer.id).content)

        transfer.refresh_from_db()
        self.assertEqual(cancelled['code'], 0)
        self.assertEqual(transfer.status, 5)
        self.assertEqual(
            Inventory.objects.get(item=self.item, warehouse=self.source_warehouse).quantity,
            10,
        )


class InventoryOrderAndCheckWorkflowTests(TestCase):
    def test_production_stock_documents_cannot_be_created_through_manual_inventory_api(self):
        for view, type_key, route in (
            (StockInView, 'stock_in_type', '/inventory/api/stockin/'),
            (StockOutView, 'stock_out_type', '/inventory/api/stockout/'),
        ):
            with self.subTest(route=route):
                response = self.response_data(view().create(self.request(route, {type_key: 'production'})))
                self.assertEqual(response['code'], 1)
                self.assertIn('过账生成', response['msg'])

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

    def test_purchase_due_date_is_saved_and_rejects_invalid_or_pre_order_dates(self):
        response = self.response_data(PurchaseOrderView().create(self.request('/inventory/api/purchase/', {
            'supplier_id': self.supplier.id,
            'warehouse_id': self.warehouse.id,
            'order_date': '2026-10-01',
            'payment_due_date': '2026-10-20',
            'items': [{'item_id': self.item.id, 'quantity': '1', 'unit_price': '12'}],
        })))
        self.assertEqual(response['code'], 0)
        order = PurchaseOrder.objects.get(pk=response['data']['id'])
        self.assertEqual(str(order.payment_due_date), '2026-10-20')

        invalid = self.response_data(PurchaseOrderView().create(self.request('/inventory/api/purchase/', {
            'supplier_id': self.supplier.id,
            'order_date': '2026-10-01',
            'payment_due_date': '2026-09-30',
            'items': [{'item_id': self.item.id, 'quantity': '1', 'unit_price': '12'}],
        })))
        self.assertEqual(invalid['code'], 1)
        self.assertIn('不能早于订单日期', invalid['msg'])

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

        # Changing the master prices must not reprice an existing order or its shipment.
        InventoryItem.objects.filter(pk=self.item.pk).update(retail_price=300, wholesale_price=500)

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
        self.assertEqual(order.items.get().unit_price, 20)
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

    def test_purchase_order_supports_multiple_partial_receipts(self):
        created = self.response_data(PurchaseOrderView().create(self.request('/inventory/api/purchase/', {
            'supplier_id': self.supplier.id,
            'warehouse_id': self.warehouse.id,
            'items': [{'item_id': self.item.id, 'quantity': '10', 'unit_price': '12'}],
        })))
        order = PurchaseOrder.objects.get(pk=created['data']['id'])
        order_item = order.items.get()

        first_receipt = self.response_data(PurchaseOrderView().check(self.request('/inventory/api/purchase/check/', {
            'items': [{'purchase_order_item_id': order_item.id, 'quantity': '4', 'batch_number': 'PO-PART-1'}],
        }), order.id))
        stock_in = StockIn.objects.get(pk=first_receipt['data']['stock_in_id'])
        self.assertEqual(self.response_data(StockInView().check(self.request('/inventory/api/stockin/check/'), stock_in.id))['code'], 0)
        self.assertEqual(self.response_data(StockInView().stock_in(self.request('/inventory/api/stockin/stock/'), stock_in.id))['code'], 0)

        order.refresh_from_db()
        order_item.refresh_from_db()
        self.assertEqual(order.status, 3)
        self.assertEqual(order_item.received_quantity, 4)

        second_receipt = self.response_data(PurchaseOrderView().check(self.request('/inventory/api/purchase/check/', {
            'items': [{'purchase_order_item_id': order_item.id, 'quantity': '6', 'batch_number': 'PO-PART-2'}],
        }), order.id))
        second_stock_in = StockIn.objects.get(pk=second_receipt['data']['stock_in_id'])
        self.assertEqual(self.response_data(StockInView().check(self.request('/inventory/api/stockin/check/'), second_stock_in.id))['code'], 0)
        self.assertEqual(self.response_data(StockInView().stock_in(self.request('/inventory/api/stockin/stock/'), second_stock_in.id))['code'], 0)

        order.refresh_from_db()
        order_item.refresh_from_db()
        self.assertEqual(order.status, 4)
        self.assertEqual(order_item.received_quantity, 10)

    def test_sales_order_reserves_stock_and_cancel_releases_it(self):
        inventory = Inventory.objects.create(
            item=self.item, warehouse=self.warehouse, batch_number='RESERVE-BATCH', quantity=6, unit_cost=10,
        )
        created = self.response_data(SalesOrderView().create(self.request('/inventory/api/sales/', {
            'customer_id': self.customer.id,
            'warehouse_id': self.warehouse.id,
            'items': [{'item_id': self.item.id, 'batch_number': 'RESERVE-BATCH', 'quantity': '4', 'unit_price': '20'}],
        })))
        order = SalesOrder.objects.get(pk=created['data']['id'])

        checked = self.response_data(SalesOrderView().check(self.request('/inventory/api/sales/check/'), order.id))
        stock_out = StockOut.objects.get(pk=checked['data']['stock_out_id'])
        inventory.refresh_from_db()
        self.assertEqual(inventory.locked_quantity, 4)
        self.assertEqual(inventory.available_quantity, 2)

        cancelled = self.response_data(StockOutView().cancel(self.request('/inventory/api/stockout/cancel/'), stock_out.id))
        self.assertEqual(cancelled['code'], 0)
        inventory.refresh_from_db()
        stock_out.refresh_from_db()
        self.assertEqual(inventory.locked_quantity, 0)
        self.assertEqual(stock_out.status, 4)

    def test_unexecuted_stock_in_can_be_cancelled_without_changing_inventory(self):
        stock_in = StockIn.objects.create(
            code='IN-CANCEL-001', stock_in_type='other', warehouse=self.warehouse,
        )
        cancelled = self.response_data(StockInView().cancel(
            self.request('/inventory/api/stockin/cancel/'), stock_in.id))
        self.assertEqual(cancelled['code'], 0)
        stock_in.refresh_from_db()
        self.assertEqual(stock_in.status, 4)
        self.assertFalse(Inventory.objects.filter(warehouse=self.warehouse).exists())

    def test_configured_accounts_create_balanced_draft_vouchers(self):
        inventory_account = ChartOfAccount.objects.create(
            code='1405', name='库存商品', account_type='asset')
        clearing_account = ChartOfAccount.objects.create(
            code='2202', name='应付暂估', account_type='liability', balance_direction='credit')
        cost_account = ChartOfAccount.objects.create(
            code='6401', name='主营业务成本', account_type='cost')
        variance_account = ChartOfAccount.objects.create(
            code='1406', name='存货成本差异', account_type='asset')
        InventoryAccountingProfile.objects.create(
            inventory_account=inventory_account,
            purchase_clearing_account=clearing_account,
            cost_of_sales_account=cost_account,
            cost_variance_account=variance_account,
        )
        stock_in = StockIn.objects.create(
            code='IN-ACCOUNTING-001', stock_in_type='purchase', warehouse=self.warehouse, status=2,
            total_quantity=2, total_amount=24,
        )
        stock_in.items.create(
            item=self.item, batch_number='ACCOUNTING-BATCH', quantity=2, unit_cost=12, amount=24)
        self.assertEqual(self.response_data(StockInView().stock_in(
            self.request('/inventory/api/stockin/stock/'), stock_in.id))['code'], 0)
        receipt_voucher = LedgerVoucher.objects.get(
            source_type='inventory_purchase_receipt', source_id=stock_in.id)
        self.assertEqual(receipt_voucher.debit_amount, 24)
        self.assertEqual(receipt_voucher.credit_amount, 24)
        self.assertEqual(receipt_voucher.lines.count(), 2)

        stock_out = StockOut.objects.create(
            code='OUT-ACCOUNTING-001', stock_out_type='sale', warehouse=self.warehouse, status=2,
            total_quantity=1,
        )
        stock_out.items.create(
            item=self.item, batch_number='ACCOUNTING-BATCH', quantity=1, unit_cost=12, amount=12)
        self.assertEqual(self.response_data(StockOutView().stock_out(
            self.request('/inventory/api/stockout/stock/'), stock_out.id))['code'], 0)
        shipment_voucher = LedgerVoucher.objects.get(
            source_type='inventory_sales_shipment', source_id=stock_out.id)
        self.assertEqual(shipment_voucher.debit_amount, 12)
        self.assertEqual(shipment_voucher.credit_amount, 12)
        self.assertEqual(shipment_voucher.lines.count(), 2)

    def test_purchase_and_sales_returns_reverse_quantities(self):
        purchase = self.response_data(PurchaseOrderView().create(self.request('/inventory/api/purchase/', {
            'supplier_id': self.supplier.id,
            'warehouse_id': self.warehouse.id,
            'items': [{'item_id': self.item.id, 'quantity': '5', 'unit_price': '12'}],
        })))
        purchase_order = PurchaseOrder.objects.get(pk=purchase['data']['id'])
        receipt = self.response_data(PurchaseOrderView().check(self.request('/inventory/api/purchase/check/'), purchase_order.id))
        stock_in = StockIn.objects.get(pk=receipt['data']['stock_in_id'])
        self.response_data(StockInView().check(self.request('/inventory/api/stockin/check/'), stock_in.id))
        self.response_data(StockInView().stock_in(self.request('/inventory/api/stockin/stock/'), stock_in.id))

        purchase_return = self.response_data(PurchaseReturnView().create(self.request('/inventory/api/purchase/return/', {
            'stock_in_id': stock_in.id,
            'items': [{'stock_in_item_id': stock_in.items.get().id, 'quantity': '2'}],
        })))
        return_out = StockOut.objects.get(pk=purchase_return['data']['stock_out_id'])
        self.response_data(StockOutView().check(self.request('/inventory/api/stockout/check/'), return_out.id))
        self.response_data(StockOutView().stock_out(self.request('/inventory/api/stockout/stock/'), return_out.id))
        purchase_order.refresh_from_db()
        self.assertEqual(purchase_order.received_quantity, 3)

        sales = self.response_data(SalesOrderView().create(self.request('/inventory/api/sales/', {
            'customer_id': self.customer.id,
            'warehouse_id': self.warehouse.id,
            'items': [{'item_id': self.item.id, 'batch_number': stock_in.items.get().batch_number, 'quantity': '2', 'unit_price': '20'}],
        })))
        sales_order = SalesOrder.objects.get(pk=sales['data']['id'])
        shipment = self.response_data(SalesOrderView().check(self.request('/inventory/api/sales/check/'), sales_order.id))
        sales_out = StockOut.objects.get(pk=shipment['data']['stock_out_id'])
        self.response_data(StockOutView().check(self.request('/inventory/api/stockout/check/'), sales_out.id))
        self.response_data(StockOutView().stock_out(self.request('/inventory/api/stockout/stock/'), sales_out.id))

        sales_return = self.response_data(SalesReturnView().create(self.request('/inventory/api/sales/return/', {
            'stock_out_id': sales_out.id,
            'items': [{'stock_out_item_id': sales_out.items.get().id, 'quantity': '1'}],
        })))
        return_in = StockIn.objects.get(pk=sales_return['data']['stock_in_id'])
        self.response_data(StockInView().check(self.request('/inventory/api/stockin/check/'), return_in.id))
        self.response_data(StockInView().stock_in(self.request('/inventory/api/stockin/stock/'), return_in.id))
        sales_order.refresh_from_db()
        self.assertEqual(sales_order.shipped_quantity, 1)

    def test_cost_adjustment_requires_approval_and_expiry_scan_creates_alert(self):
        inventory = Inventory.objects.create(
            item=self.item, warehouse=self.warehouse, batch_number='COST-BATCH', quantity=4,
            unit_cost=10, expiry_date=timezone.now().date() + timedelta(days=5),
        )
        created = self.response_data(InventoryCostAdjustmentView().create(self.request('/inventory/api/cost-adjustment/', {
            'inventory_id': inventory.id,
            'new_unit_cost': '13',
            'remark': '供应商结算价调整',
        })))
        adjustment = InventoryCostAdjustment.objects.get(pk=created['data']['id'])
        self.assertEqual(adjustment.status, 'pending')
        inventory.refresh_from_db()
        self.assertEqual(inventory.unit_cost, 10)

        self.assertEqual(self.response_data(InventoryCostAdjustmentView().approve(
            self.request('/inventory/api/cost-adjustment/approve/'), adjustment.id))['code'], 0)
        inventory.refresh_from_db()
        self.assertEqual(inventory.unit_cost, 13)
        self.assertTrue(StockTransaction.objects.filter(reference_type='InventoryCostAdjustment', reference_id=adjustment.id).exists())

        scanned = self.response_data(InventoryAlertView().refresh_expiring(
            self.request('/inventory/api/alert/refresh-expiring/', {'days': 30})))
        self.assertEqual(scanned['code'], 0)
        alert = InventoryAlert.objects.get(
            item=self.item, warehouse=self.warehouse, alert_type='expiring')
        self.assertEqual(alert.batch_number, 'COST-BATCH')
        handled = self.response_data(InventoryAlertView().handle(
            self.request('/inventory/api/alert/handle/', {'remark': '已安排优先出库'}), alert.id))
        self.assertEqual(handled['code'], 0)
        alert.refresh_from_db()
        self.assertEqual(alert.status, 2)
