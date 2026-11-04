from decimal import Decimal
import json

from django.core.exceptions import ValidationError
from django.db.models import Sum
from django.test import RequestFactory, TestCase
from django.contrib.auth.models import Group
from django.utils import timezone

from apps.contract.models import Contract, Supplier
from apps.customer.models import Customer
from apps.inventory.fulfillment import (
    allocate_cargo,
    submit_overdue_fulfillment_request,
    allocate_transport_fee,
    create_delivery_note,
    create_purchase_flow,
    create_shipment,
    complete_insurance_task,
    get_sales_order_trace,
    update_shipment,
)
from apps.inventory.models import (
    CargoAllocation,
    DeliveryNote,
    Inventory,
    InventoryCategory,
    InventoryItem,
    PurchaseFlowRecord,
    PurchaseOrder,
    SalesOrder,
    Shipment,
    StockIn,
    StockInItem,
    TransportFee,
    TransportFeeAllocation,
    DeliveryNoteFee,
    CargoInsuranceTask,
    Warehouse,
)
from apps.inventory.views import (
    DeliveryNoteFeeImportView, FulfillmentView, SalesOrderTraceView, ShipmentStatusView,
)
from apps.user.models import Admin
from apps.approval.models import Approval
from apps.approval.services.business_approval import process_business_approval


class FulfillmentTraceTests(TestCase):
    def setUp(self):
        self.warehouse = Warehouse.objects.create(name='追踪仓', code='WH-TRACE')
        category = InventoryCategory.objects.create(name='追踪类', code='CAT-TRACE')
        self.item = InventoryItem.objects.create(
            name='追踪物料', code='ITEM-TRACE', category=category, unit='吨', weight=Decimal('2.5')
        )
        self.supplier = Supplier.objects.create(name='追踪供应商', code='SUP-TRACE')
        self.customer = Customer.objects.create(name='追踪客户')
        self.user = Admin.objects.create_user(username='fulfillment-user', password='test-pass-123')
        self.user.status = 1
        self.user.save(update_fields=['status'])
        self.factory = RequestFactory()
        self.purchase = PurchaseOrder.objects.create(
            code='PO-TRACE', supplier=self.supplier, warehouse=self.warehouse,
            order_date='2026-10-01', total_quantity=10, total_amount=100,
        )
        self.purchase_item = self.purchase.items.create(
            item=self.item, quantity=10, unit_price=10, amount=100, unit_cost=10,
        )
        self.stock_in = StockIn.objects.create(
            code='IN-TRACE', stock_in_type='purchase', warehouse=self.warehouse,
            supplier=self.supplier, purchase_order=self.purchase, status=3,
        )
        self.stock_in_item = StockInItem.objects.create(
            stock_in=self.stock_in, item=self.item, purchase_order_item=self.purchase_item,
            batch_number='BATCH-TRACE', quantity=10, unit_cost=10, amount=100,
        )
        Inventory.objects.create(
            item=self.item, warehouse=self.warehouse, batch_number='BATCH-TRACE',
            quantity=10, available_quantity=10, unit_cost=10,
        )
        self.sales = SalesOrder.objects.create(
            code='SO-TRACE', customer=self.customer, warehouse=self.warehouse,
            order_date='2026-10-02', total_quantity=6, total_amount=180,
        )
        self.sales_item = self.sales.items.create(
            item=self.item, quantity=6, unit_price=30, amount=180,
        )

    def test_purchase_flow_is_unique_and_cannot_exceed_source_quantity(self):
        flow = create_purchase_flow(
            self.purchase_item, 'delivery', Decimal('6'), receiver='追踪客户'
        )
        self.assertTrue(flow.flow_id)
        with self.assertRaises(ValidationError):
            create_purchase_flow(self.purchase_item, 'loss', Decimal('5'))
        self.assertEqual(PurchaseFlowRecord.objects.count(), 1)

    def test_non_cif_order_requires_completed_insurance_before_allocation(self):
        self.sales.trade_term = 'FOB'
        self.sales.save(update_fields=['trade_term'])
        CargoInsuranceTask.objects.create(sales_order=self.sales, trade_term='FOB', status='pending')
        with self.assertRaisesRegex(ValidationError, '保险待办未完成'):
            allocate_cargo(self.sales_item, self.stock_in_item, Decimal('1'))

    def test_contract_sales_requires_approved_and_countersigned_contract_before_fulfillment(self):
        self.sales.order_type = 'contract'
        self.sales.save(update_fields=['order_type'])
        with self.assertRaisesRegex(ValidationError, '必须关联销售合同'):
            allocate_cargo(self.sales_item, self.stock_in_item, Decimal('1'))

        contract = Contract.objects.create(
            code='CT-FULFILLMENT', name='履约合同', customer='追踪客户',
            customer_id=self.customer.id, sign_time=1, check_status=1,
        )
        self.sales.contract = contract
        self.sales.save(update_fields=['contract'])
        with self.assertRaisesRegex(ValidationError, '尚未审批通过'):
            allocate_cargo(self.sales_item, self.stock_in_item, Decimal('1'))

        contract.check_status = 2
        contract.save(update_fields=['check_status'])
        with self.assertRaisesRegex(ValidationError, '回签日期和回签文件'):
            allocate_cargo(self.sales_item, self.stock_in_item, Decimal('1'))
        with self.assertRaisesRegex(ValidationError, '回签日期和回签文件'):
            create_shipment(self.sales, code='SHP-UNSIGNED', items=[(CargoAllocation(
                allocation_id='AL-UNSIGNED', sales_order_item=self.sales_item,
                stock_in_item=self.stock_in_item, quantity=Decimal('1'),
            ), Decimal('1'))])

        contract.scan_file = 'contract_scans/signed.pdf'
        contract.save(update_fields=['scan_file'])
        allocation = allocate_cargo(self.sales_item, self.stock_in_item, Decimal('1'))
        self.assertEqual(allocation.quantity, Decimal('1'))

    def test_full_payment_contract_can_start_allocation_before_counter_signature(self):
        from apps.finance.models import Income

        self.sales.order_type = 'contract'
        self.sales.payment_terms = '全款发货'
        self.sales.save(update_fields=['order_type', 'payment_terms'])
        contract = Contract.objects.create(
            code='CT-FULL-PAYMENT', name='全款履约合同', customer='追踪客户',
            customer_id=self.customer.id, check_status=2,
        )
        self.sales.contract = contract
        self.sales.save(update_fields=['contract'])
        Income.objects.create(
            order_id=self.sales.id, amount=Decimal('180'),
            income_date=timezone.now(), create_time=int(timezone.now().timestamp()),
        )
        allocation = allocate_cargo(self.sales_item, self.stock_in_item, Decimal('1'))
        self.assertEqual(allocation.quantity, Decimal('1'))

    def test_credit_check_uses_only_the_current_allocation_value(self):
        from apps.customer.models import CustomerCreditProfile
        CustomerCreditProfile.objects.create(customer=self.customer, credit_limit=Decimal('35'))
        self.assertEqual(allocate_cargo(self.sales_item, self.stock_in_item, Decimal('1')).quantity, Decimal('1'))

    def test_full_payment_terms_require_order_receipt_before_allocation(self):
        from apps.finance.models import Income

        self.sales.payment_terms = '全款发货'
        self.sales.save(update_fields=['payment_terms'])
        with self.assertRaisesRegex(ValidationError, '全款'):
            allocate_cargo(self.sales_item, self.stock_in_item, Decimal('1'))

        Income.objects.create(
            order_id=self.sales.id, amount=Decimal('180'),
            income_date=timezone.now(), create_time=int(timezone.now().timestamp()),
        )
        self.assertEqual(allocate_cargo(self.sales_item, self.stock_in_item, Decimal('1')).quantity, Decimal('1'))

    def test_deposit_terms_require_current_allocation_receipt(self):
        from apps.finance.models import Income

        self.sales.payment_terms = '定金发货'
        self.sales.save(update_fields=['payment_terms'])
        with self.assertRaisesRegex(ValidationError, '定金'):
            allocate_cargo(self.sales_item, self.stock_in_item, Decimal('1'))

        Income.objects.create(
            order_id=self.sales.id, amount=Decimal('30'),
            income_date=timezone.now(), create_time=int(timezone.now().timestamp()),
        )
        self.assertEqual(allocate_cargo(self.sales_item, self.stock_in_item, Decimal('1')).quantity, Decimal('1'))

    def test_unrecognized_payment_terms_keep_existing_allocation_flow(self):
        self.sales.payment_terms = '按合同约定付款'
        self.sales.save(update_fields=['payment_terms'])
        self.assertEqual(allocate_cargo(self.sales_item, self.stock_in_item, Decimal('1')).quantity, Decimal('1'))

    def test_overdue_allocation_requires_manager_and_is_consumed_once(self):
        from apps.finance.models import AccountsReceivable

        AccountsReceivable.objects.create(
            code='AR-OVERDUE-FULFILL', customer_id=self.customer.id, order_id=self.sales.id,
            amount=Decimal('10'), received_amount=Decimal('0'), status='overdue',
        )
        manager_group = Group.objects.create(name='业务经理')
        manager = Admin.objects.create_user(username='fulfillment-manager', password='test-pass-123')
        manager.status = 1
        manager.save(update_fields=['status'])
        manager.groups.add(manager_group)

        request = submit_overdue_fulfillment_request(
            self.sales_item, self.stock_in_item, Decimal('2'), self.user,
        )
        approval = Approval.objects.get(business_type='overdue_fulfillment', business_id=request.pk)
        self.assertEqual(approval.status, 1)
        self.assertFalse(CargoAllocation.objects.exists())

        with self.assertRaises(PermissionError):
            process_business_approval(approval, self.user, 'approve', '同意')
        process_business_approval(approval, manager, 'approve', '同意')
        self.assertEqual(CargoAllocation.objects.filter(sales_order_item=self.sales_item).count(), 1)
        self.assertEqual(request.__class__.objects.get(pk=request.pk).status, 'fulfilled')

        with self.assertRaises((ValueError, PermissionError)):
            process_business_approval(approval, manager, 'approve', '重复操作')
        self.assertEqual(CargoAllocation.objects.filter(sales_order_item=self.sales_item).count(), 1)

    def test_overdue_allocation_request_requires_configured_manager(self):
        from apps.finance.models import AccountsReceivable

        AccountsReceivable.objects.create(
            code='AR-OVERDUE-NO-MANAGER', customer_id=self.customer.id, order_id=self.sales.id,
            amount=Decimal('10'), received_amount=Decimal('0'), status='overdue',
        )
        with self.assertRaisesRegex(ValidationError, '业务经理'):
            submit_overdue_fulfillment_request(
                self.sales_item, self.stock_in_item, Decimal('1'), self.user,
            )

    def test_allocation_api_submits_overdue_request_for_manager_approval(self):
        from apps.finance.models import AccountsReceivable

        AccountsReceivable.objects.create(
            code='AR-OVERDUE-API', customer_id=self.customer.id, order_id=self.sales.id,
            amount=Decimal('10'), received_amount=Decimal('0'), status='overdue',
        )
        group = Group.objects.create(name='业务经理')
        manager = Admin.objects.create_user(username='fulfillment-api-manager', password='test-pass-123')
        manager.status = 1
        manager.save(update_fields=['status'])
        manager.groups.add(group)
        request = self.factory.post('/inventory/api/fulfillment/allocation/', data=json.dumps({
            'sales_order_item_id': self.sales_item.pk,
            'stock_in_item_id': self.stock_in_item.pk,
            'quantity': '2',
        }), content_type='application/json')
        request.user = self.user

        response = FulfillmentView.as_view({'post': 'create_allocation'})(request)
        payload = json.loads(response.content)
        self.assertEqual(response.status_code, 202)
        self.assertEqual(payload['data']['status'], 'pending_approval')
        self.assertFalse(CargoAllocation.objects.exists())
        self.assertTrue(Approval.objects.filter(
            business_type='overdue_fulfillment', status=1,
        ).exists())

    def test_manager_approval_rechecks_stock_before_consuming_request(self):
        from apps.finance.models import AccountsReceivable

        AccountsReceivable.objects.create(
            code='AR-OVERDUE-STALE-STOCK', customer_id=self.customer.id, order_id=self.sales.id,
            amount=Decimal('10'), received_amount=Decimal('0'), status='overdue',
        )
        group = Group.objects.create(name='业务经理')
        manager = Admin.objects.create_user(username='fulfillment-stock-manager', password='test-pass-123')
        manager.status = 1
        manager.save(update_fields=['status'])
        manager.groups.add(group)
        request = submit_overdue_fulfillment_request(
            self.sales_item, self.stock_in_item, Decimal('2'), self.user,
        )
        approval = Approval.objects.get(business_type='overdue_fulfillment', business_id=request.pk)
        self.stock_in_item.quantity = Decimal('1')
        self.stock_in_item.save(update_fields=['quantity'])

        with self.assertRaisesRegex(ValidationError, '超过入库批次可用数量'):
            process_business_approval(approval, manager, 'approve', '同意')
        approval.refresh_from_db()
        request.refresh_from_db()
        self.assertEqual(approval.status, 1)
        self.assertEqual(request.status, 'pending')
        self.assertFalse(CargoAllocation.objects.exists())

    def test_approval_http_action_commits_allocation_atomically(self):
        from apps.finance.models import AccountsReceivable

        AccountsReceivable.objects.create(
            code='AR-OVERDUE-HTTP', customer_id=self.customer.id, order_id=self.sales.id,
            amount=Decimal('10'), received_amount=Decimal('0'), status='overdue',
        )
        group = Group.objects.create(name='业务经理')
        manager = Admin.objects.create_user(username='fulfillment-http-manager', password='test-pass-123')
        manager.status = 1
        manager.save(update_fields=['status'])
        manager.groups.add(group)
        approval_request = submit_overdue_fulfillment_request(
            self.sales_item, self.stock_in_item, Decimal('2'), self.user,
        )
        approval = Approval.objects.get(business_type='overdue_fulfillment', business_id=approval_request.pk)
        from apps.approval.views import approval_action
        http_request = self.factory.post(
            f'/approval/api/{approval.pk}/action/',
            data=json.dumps({'action': 'approve', 'comment': '同意'}),
            content_type='application/json',
        )
        http_request.user = manager
        response = approval_action.__wrapped__.__wrapped__(http_request, approval.pk)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(CargoAllocation.objects.count(), 1)
        approval_request.refresh_from_db()
        self.assertEqual(approval_request.status, 'fulfilled')

    def test_non_cif_insurance_blocks_delivery_note(self):
        self.sales.trade_term = 'FOB'
        self.sales.save(update_fields=['trade_term'])
        CargoInsuranceTask.objects.create(sales_order=self.sales, trade_term='FOB', status='pending')
        allocation = CargoAllocation.objects.create(
            allocation_id='AL-INSURANCE', sales_order_item=self.sales_item,
            stock_in_item=self.stock_in_item, quantity=Decimal('2'),
        )
        with self.assertRaisesRegex(ValidationError, '保险待办未完成'):
            create_delivery_note(self.sales, 'DN-INSURANCE', [(allocation, Decimal('1'))])

    def test_insurance_completion_requires_a_policy_reference(self):
        task = CargoInsuranceTask.objects.create(sales_order=self.sales, trade_term='FOB', status='pending')
        with self.assertRaisesRegex(ValidationError, '必须填写保单号'):
            complete_insurance_task(task, '')
        complete_insurance_task(task, 'POLICY-001')
        task.refresh_from_db()
        self.assertEqual(task.status, 'completed')
        self.assertEqual(task.policy_reference, 'POLICY-001')

    def test_allocation_requires_real_source_and_cannot_exceed_stock_batch(self):
        allocation = allocate_cargo(self.sales_item, self.stock_in_item, Decimal('4'))
        self.assertEqual(allocation.quantity, Decimal('4'))
        with self.assertRaises(ValidationError):
            allocate_cargo(self.sales_item, self.stock_in_item, Decimal('7'))
        self.assertEqual(CargoAllocation.objects.count(), 1)

    def test_shipment_and_delivery_keep_independent_stage_events(self):
        allocation = allocate_cargo(self.sales_item, self.stock_in_item, Decimal('4'))
        shipment = create_shipment(
            self.sales, code='SHP-TRACE', items=[(allocation, Decimal('4'))],
            transport_status='in_transit', customs_status='pending', next_action='上传提单'
        )
        delivery = create_delivery_note(
            self.sales, code='DN-TRACE', items=[(allocation, Decimal('4'))]
        )
        self.assertEqual(shipment.items.get().quantity, Decimal('4'))
        self.assertEqual(delivery.items.get().quantity, Decimal('4'))
        trace = get_sales_order_trace(self.sales)
        self.assertEqual(trace['allocated_quantity'], Decimal('4'))
        self.assertEqual(trace['delivered_quantity'], Decimal('4'))
        self.assertEqual(trace['next_actions'], ['上传提单'])
        self.assertIn('transport', trace['stages'])
        self.assertIn('delivery', trace['stages'])

    def test_shipment_stage_changes_are_logged_without_overwriting_other_stages(self):
        allocation = allocate_cargo(self.sales_item, self.stock_in_item, Decimal('4'))
        shipment = create_shipment(self.sales, code='SHP-STATE', items=[(allocation, Decimal('4'))])
        update_shipment(shipment, actor=None, customs_status='cleared', next_action='上传签收单')
        update_shipment(shipment, actor=None, transport_status='in_transit')
        shipment.refresh_from_db()
        self.assertEqual(shipment.customs_status, 'cleared')
        self.assertEqual(shipment.transport_status, 'in_transit')
        self.assertEqual(shipment.next_action, '上传签收单')
        self.assertEqual(shipment.status_events.count(), 3)
        with self.assertRaises(ValidationError):
            update_shipment(shipment, actor=None, customs_status='in_transit')
        with self.assertRaises(ValidationError):
            update_shipment(shipment, actor=None, status='delivered')

    def test_transport_fee_is_distributed_by_weight_and_reconciles(self):
        allocation = allocate_cargo(self.sales_item, self.stock_in_item, Decimal('4'))
        first = create_delivery_note(
            self.sales, code='DN-TRACE-1', items=[(allocation, Decimal('2'))]
        )
        second = create_delivery_note(
            self.sales, code='DN-TRACE-2', items=[(allocation, Decimal('2'))]
        )
        fee = TransportFee.objects.create(code='FEE-TRACE', amount=Decimal('100'))
        rows = allocate_transport_fee(fee, [first, second])
        self.assertEqual(len(rows), 2)
        self.assertEqual(
            TransportFeeAllocation.objects.filter(fee=fee).aggregate(total=Sum('amount'))['total'], Decimal('100.00')
        )
        self.assertEqual(rows[0].amount, Decimal('50.00'))
        self.assertEqual(rows[1].amount, Decimal('50.00'))

    def test_manual_transport_fee_allocation_must_reconcile_and_is_recorded(self):
        allocation = allocate_cargo(self.sales_item, self.stock_in_item, Decimal('4'))
        first = create_delivery_note(self.sales, 'DN-MANUAL-1', [(allocation, Decimal('2'))])
        second = create_delivery_note(self.sales, 'DN-MANUAL-2', [(allocation, Decimal('2'))])
        fee = TransportFee.objects.create(code='FEE-MANUAL', amount=Decimal('100'))
        with self.assertRaisesRegex(ValidationError, '必须使用送货单ID到金额的对象'):
            allocate_transport_fee(fee, [first, second], ['60', '40'])
        with self.assertRaisesRegex(ValidationError, '必须等于运输费用'):
            allocate_transport_fee(fee, [first, second], {first.id: '60', second.id: '30'})
        rows = allocate_transport_fee(fee, [first, second], {first.id: '60', second.id: '40'})
        self.assertEqual([row.manual_adjustment for row in rows], [True, True])
        self.assertEqual(sum(row.amount for row in rows), Decimal('100.00'))

    def test_sales_order_trace_endpoint_returns_json(self):
        allocation = allocate_cargo(self.sales_item, self.stock_in_item, Decimal('2'))
        create_shipment(self.sales, code='SHP-API', items=[(allocation, Decimal('2'))])
        request = self.factory.get(f'/inventory/api/sales/{self.sales.id}/trace/')
        request.user = self.user
        response = SalesOrderTraceView.as_view({'get': 'get'})(request, pk=self.sales.id)
        payload = json.loads(response.content)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(payload['data']['cargo'][0]['purchase_order_code'], 'PO-TRACE')
        self.assertEqual(payload['data']['stages']['transport'], 'pending')

    def test_shipment_status_endpoint_logs_stage_update(self):
        allocation = allocate_cargo(self.sales_item, self.stock_in_item, Decimal('2'))
        shipment = create_shipment(self.sales, code='SHP-API-STATE', items=[(allocation, Decimal('2'))])
        request = self.factory.post(
            f'/inventory/api/shipment/{shipment.id}/status/',
            data=json.dumps({'customs_status': 'cleared', 'next_action': '归档报关资料'}),
            content_type='application/json',
        )
        request.user = self.user
        response = ShipmentStatusView.as_view({'post': 'update'})(request, pk=shipment.id)
        shipment.refresh_from_db()
        self.assertEqual(json.loads(response.content)['code'], 0)
        self.assertEqual(shipment.customs_status, 'cleared')
        self.assertEqual(shipment.status_events.count(), 2)

    def test_fulfillment_api_creates_allocations_with_source_validation(self):
        request = self.factory.post(
            '/inventory/api/fulfillment/allocation/',
            data=json.dumps({
                'sales_order_item_id': self.sales_item.id,
                'stock_in_item_id': self.stock_in_item.id,
                'quantity': '3',
            }),
            content_type='application/json',
        )
        request.user = self.user
        response = FulfillmentView.as_view({'post': 'create_allocation'})(request)
        self.assertEqual(json.loads(response.content)['code'], 0)
        self.assertEqual(CargoAllocation.objects.get().quantity, Decimal('3'))


class DeliveryNoteFeeImportTests(FulfillmentTraceTests):
    def test_customer_receipt_upload_requires_delivered_note_and_archives_file(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        from apps.inventory.views import FulfillmentView

        allocation = allocate_cargo(self.sales_item, self.stock_in_item, Decimal('1'))
        note = create_delivery_note(self.sales, 'DN-RECEIPT-1', [(allocation, Decimal('1'))])
        request = self.factory.post('/inventory/api/fulfillment/delivery-note/1/receipt/', {
            'confirmed_date': '2026-10-20',
            'file': SimpleUploadedFile('receipt.pdf', b'%PDF-1.4 receipt', content_type='application/pdf'),
        })
        request.user = self.user
        response = FulfillmentView.as_view({'post': 'confirm_delivery_receipt'})(request, pk=note.id)
        self.assertEqual(json.loads(response.content)['code'], 1)

        note.status = 'delivered'
        note.save(update_fields=['status'])
        request = self.factory.post('/inventory/api/fulfillment/delivery-note/1/receipt/', {
            'confirmed_date': '2026-10-20',
            'file': SimpleUploadedFile('receipt.pdf', b'%PDF-1.4 receipt', content_type='application/pdf'),
        })
        request.user = self.user
        response = FulfillmentView.as_view({'post': 'confirm_delivery_receipt'})(request, pk=note.id)
        self.assertEqual(json.loads(response.content)['code'], 0)
        note.refresh_from_db()
        self.assertTrue(note.customer_receipt_file.name.startswith('delivery_receipts/'))
        self.assertTrue(note.customer_receipt_file.name.endswith('.pdf'))
        self.assertIn('receipt', note.customer_receipt_file.name)
        self.assertEqual(note.customer_receipt_date.isoformat(), '2026-10-20')

    def create_fee_workbook(self, rows, headers=None):
        from io import BytesIO
        from openpyxl import Workbook
        from django.core.files.uploadedfile import SimpleUploadedFile

        workbook = Workbook()
        sheet = workbook.active
        sheet.append(headers or ['送货单编码', '费用项目', '金额'])
        for row in rows:
            sheet.append(row)
        content = BytesIO()
        workbook.save(content)
        return SimpleUploadedFile(
            '物流费用.xlsx', content.getvalue(),
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        )

    def test_import_matches_known_rows_and_keeps_unmatched_rows_for_review(self):
        from apps.inventory.fulfillment import create_delivery_note
        allocation = allocate_cargo(self.sales_item, self.stock_in_item, Decimal('2'))
        note = create_delivery_note(self.sales, 'DN-IMPORT-1', [(allocation, Decimal('2'))])
        request = self.factory.post('/inventory/api/fulfillment/delivery-note-fees/import/', {
            'file': self.create_fee_workbook([
                [note.code, '海运费', '125.50'],
                ['DN-MISSING', '报关费', '30'],
                [note.code, '未知费用', '10'],
            ])})
        request.user = self.user
        response = DeliveryNoteFeeImportView.as_view({'post': 'import_file'})(request)

        self.assertEqual(response.status_code, 200)
        payload = json.loads(response.content)
        self.assertEqual(payload['code'], 0)
        self.assertEqual(DeliveryNoteFee.objects.count(), 3)
        matched = DeliveryNoteFee.objects.get(source_row=2)
        self.assertEqual(matched.delivery_note, note)
        self.assertEqual(matched.fee_type, 'sea_freight')
        self.assertEqual(matched.status, 'pending')
        self.assertEqual(DeliveryNoteFee.objects.get(source_row=3).status, 'exception')
        self.assertEqual(DeliveryNoteFee.objects.get(source_row=4).status, 'exception')

    def test_reupload_is_idempotent_and_confirmation_requires_valid_match(self):
        from apps.inventory.fulfillment import create_delivery_note
        allocation = allocate_cargo(self.sales_item, self.stock_in_item, Decimal('2'))
        note = create_delivery_note(self.sales, 'DN-IMPORT-2', [(allocation, Decimal('2'))])
        for _ in range(2):
            request = self.factory.post('/inventory/api/fulfillment/delivery-note-fees/import/', {
                'file': self.create_fee_workbook([[note.code, '运输费', '80']])})
            request.user = self.user
            DeliveryNoteFeeImportView.as_view({'post': 'import_file'})(request)
        self.assertEqual(DeliveryNoteFee.objects.count(), 1)
        fee = DeliveryNoteFee.objects.get()
        request = self.factory.post(f'/inventory/api/fulfillment/delivery-note-fees/{fee.id}/confirm/',
                                    data=json.dumps({'delivery_note_id': note.id, 'fee_type': 'transport'}),
                                    content_type='application/json')
        request.user = self.user
        response = DeliveryNoteFeeImportView.as_view({'post': 'confirm'})(request, pk=fee.id)
        self.assertEqual(json.loads(response.content)['code'], 0)
        fee.refresh_from_db()
        self.assertEqual(fee.status, 'confirmed')
        self.assertEqual(fee.confirmed_by, self.user)

    def test_invalid_template_and_non_xlsx_upload_are_rejected_without_rows(self):
        from django.core.files.uploadedfile import SimpleUploadedFile

        for upload in (
            SimpleUploadedFile('wrong.csv', b'a,b,c', content_type='text/csv'),
            SimpleUploadedFile('broken.xlsx', b'not an excel file', content_type='application/octet-stream'),
            self.create_fee_workbook([], headers=['送货单编码', '错误列', '金额']),
        ):
            request = self.factory.post('/inventory/api/fulfillment/delivery-note-fees/import/', {'file': upload})
            request.user = self.user
            response = DeliveryNoteFeeImportView.as_view({'post': 'import_file'})(request)
            self.assertEqual(json.loads(response.content)['code'], 1)
        self.assertEqual(DeliveryNoteFee.objects.count(), 0)
