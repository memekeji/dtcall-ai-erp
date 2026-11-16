from decimal import Decimal
import json

from django.test import TestCase
from django.test import RequestFactory
from django.contrib.auth.models import Permission
from django.core.cache import cache
from django.core.exceptions import PermissionDenied

from apps.contract.models import Supplier
from apps.customer.models import Customer
from apps.finance.fulfillment_reports import monthly_delivery_profit
from apps.finance.fulfillment_reports import DeliveryProfitReportView
from apps.user.models import Admin
from apps.finance.models import CostAllocation
from apps.inventory.fulfillment import allocate_cargo, allocate_transport_fee, create_delivery_note
from apps.inventory.models import (
    InventoryCategory, InventoryItem, Inventory, PurchaseOrder, SalesOrder, StockIn,
    StockInItem, TransportFee, Warehouse, DeliveryNoteFee,
)


class MonthlyDeliveryProfitTests(TestCase):
    def setUp(self):
        self.warehouse = Warehouse.objects.create(name='利润仓', code='WH-PROFIT')
        category = InventoryCategory.objects.create(name='利润类', code='CAT-PROFIT')
        self.item = InventoryItem.objects.create(
            name='利润物料', code='ITEM-PROFIT', category=category, unit='吨', weight=2,
        )
        supplier = Supplier.objects.create(name='利润供应商', code='SUP-PROFIT')
        customer = Customer.objects.create(name='利润客户')
        purchase = PurchaseOrder.objects.create(
            code='PO-PROFIT', supplier=supplier, warehouse=self.warehouse,
            order_date='2026-10-01', total_quantity=5, total_amount=50,
        )
        purchase_item = purchase.items.create(
            item=self.item, quantity=5, unit_price=10, amount=50, unit_cost=10,
        )
        stock_in = StockIn.objects.create(
            code='IN-PROFIT', stock_in_type='purchase', warehouse=self.warehouse,
            supplier=supplier, purchase_order=purchase, status=3,
        )
        stock_in_item = StockInItem.objects.create(
            stock_in=stock_in, item=self.item, purchase_order_item=purchase_item,
            batch_number='BATCH-PROFIT', quantity=5, unit_cost=10, amount=50,
        )
        Inventory.objects.create(
            item=self.item, warehouse=self.warehouse, batch_number='BATCH-PROFIT',
            quantity=5, available_quantity=5, unit_cost=10,
        )
        sales = SalesOrder.objects.create(
            code='SO-PROFIT', customer=customer, warehouse=self.warehouse,
            order_date='2026-10-02', total_quantity=2, total_amount=60,
        )
        sales_item = sales.items.create(item=self.item, quantity=2, unit_price=30, amount=60)
        allocation = allocate_cargo(sales_item, stock_in_item, 2)
        self.delivery = create_delivery_note(sales, 'DN-PROFIT', [(allocation, 2)], status='delivered', delivery_date='2026-10-20')
        fee = TransportFee.objects.create(code='FEE-PROFIT', amount=Decimal('8'))
        allocate_transport_fee(fee, [self.delivery])

    def test_monthly_report_calculates_gross_and_net_and_lists_missing_costs(self):
        report = monthly_delivery_profit('2026-10')
        self.assertEqual(report['sales_amount'], Decimal('60.00'))
        self.assertEqual(report['purchase_cost'], Decimal('20.00'))
        self.assertEqual(report['gross_profit'], Decimal('40.00'))
        self.assertEqual(report['transport_fee'], Decimal('8.00'))
        self.assertEqual(report['net_profit'], Decimal('32.00'))
        self.assertEqual(report['missing_costs'], [])
        CostAllocation.objects.create(
            allocation_no='OVERHEAD-10', period='2026-10', source_type='overhead', source_id=0,
            total_amount=Decimal('5'), allocation_basis='租金', status='allocated', create_time=1,
        )
        report = monthly_delivery_profit('2026-10')
        self.assertEqual(report['net_profit'], Decimal('27.00'))

    def test_delivery_profit_report_endpoint_keeps_decimal_and_filters(self):
        cache.clear()
        user = Admin.objects.create_user(username='profit-api-user', password='test-pass-123')
        user.user_permissions.add(Permission.objects.get(content_type__app_label='finance', codename='view_statistics'))
        Customer.objects.filter(pk=self.delivery.customer_id).update(belong_uid=user.pk)
        request = RequestFactory().get('/finance/report/delivery-profit/?period=2026-10')
        request.user = user
        response = DeliveryProfitReportView.as_view()(request)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(json.loads(response.content)['data']['gross_profit'], '40.00')

    def test_profit_report_requires_permission_and_filters_customer_scope(self):
        cache.clear()
        user = Admin.objects.create_user(username='profit-scoped-reader', password='test-pass-123')
        request = RequestFactory().get('/finance/report/delivery-profit/?period=2026-10')
        request.user = user
        with self.assertRaises(PermissionDenied):
            DeliveryProfitReportView.as_view()(request)
        cache.clear()
        user.user_permissions.add(Permission.objects.get(content_type__app_label='finance', codename='view_statistics'))
        for attribute in ('_perm_cache', '_user_perm_cache', '_group_perm_cache'):
            user.__dict__.pop(attribute, None)
        response = DeliveryProfitReportView.as_view()(request)
        self.assertEqual(json.loads(response.content)['data']['sales_amount'], '0.00')

    def test_missing_purchase_cost_is_reported_and_not_counted_as_zero_margin(self):
        source = self.delivery.items.get().allocation.stock_in_item
        source.unit_cost = Decimal('0')
        source.save(update_fields=['unit_cost'])
        report = monthly_delivery_profit('2026-10')
        self.assertEqual(report['purchase_cost'], Decimal('0.00'))
        self.assertEqual(report['missing_costs'][0]['batch'], 'BATCH-PROFIT')

    def test_confirmed_imported_delivery_fee_is_included_in_net_profit(self):
        DeliveryNoteFee.objects.create(
            import_hash='profit-import', source_row=2, raw_delivery_note_code=self.delivery.code,
            raw_fee_name='海运费', raw_amount='12', delivery_note=self.delivery,
            fee_type='sea_freight', amount=Decimal('12'), status='confirmed',
        )
        report = monthly_delivery_profit('2026-10')
        self.assertEqual(report['transport_fee'], Decimal('20.00'))
        self.assertEqual(report['net_profit'], Decimal('20.00'))

    def test_supplier_filter_excludes_rows_without_a_verified_purchase_source(self):
        source = self.delivery.items.get().allocation.stock_in_item
        purchase_item = source.purchase_order_item
        source.purchase_order_item = None
        source.save(update_fields=['purchase_order_item'])

        report = monthly_delivery_profit('2026-10', supplier_id=purchase_item.purchase_order.supplier_id)

        self.assertEqual(report['sales_amount'], Decimal('0.00'))
        self.assertEqual(report['rows'], [])

    def test_report_rejects_noncanonical_month(self):
        with self.assertRaises(ValueError):
            monthly_delivery_profit('2026-1')
