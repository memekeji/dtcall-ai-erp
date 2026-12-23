from decimal import Decimal, InvalidOperation
import csv
import json
import logging
import hashlib
import zipfile
from io import BytesIO

from django.shortcuts import render, get_object_or_404
from django.http import HttpResponse, JsonResponse
from django.contrib.auth.decorators import login_required
from django.db import transaction, IntegrityError
from django.db.models import Sum, Count, Q
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.core.exceptions import ValidationError

from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException

from apps.customer.models import Customer
from ..models import (
    Warehouse, InventoryItem, Inventory,
    StockIn, StockInItem, StockOut, StockOutItem,
    PurchaseOrder, PurchaseOrderItem,
    SalesOrder, SalesOrderItem,
    Shipment, CargoAllocation,
    DeliveryNote, DeliveryNoteFee, TransportFee, CargoInsuranceTask,
    WarehouseFeeRule, LogisticsChargeBill, FrameworkSettlement,
    ContractDeposit, QualityClaim, CargoLoan, CargoRepurchase,
)
from ..fulfillment import (
    allocate_cargo,
    allocate_transport_fee,
    create_delivery_note,
    create_shipment,
    get_sales_order_trace,
    update_shipment,
    complete_insurance_task,
    create_purchase_flow,
    create_logistics_charge_bill,
    create_framework_settlement,
    approve_framework_settlement,
    create_repurchase,
    release_contract_deposit,
    settle_quality_claim,
    register_cargo_loan_return,
)
from ._shared import *

logger = logging.getLogger('apps.inventory.views')


class PurchaseOrderView(InventoryMixin):
    def list(self, request):
        queryset = PurchaseOrder.objects.select_related(
            'supplier', 'warehouse', 'creator').all()

        status = request.GET.get('status')

        if status:
            queryset = queryset.filter(status=status)

        queryset, count = self.paginate_queryset(request, queryset)

        data = [{
            'id': po.id,
            'code': po.code,
            'order_type': po.order_type,
            'order_type_display': po.get_order_type_display(),
            'supplier_id': po.supplier_id,
            'supplier_name': po.supplier.name,
            'warehouse_id': po.warehouse_id,
            'warehouse_name': po.warehouse.name if po.warehouse else '',
            'total_amount': str(po.total_amount),
            'total_quantity': str(po.total_quantity),
            'received_amount': str(po.received_amount),
            'received_quantity': str(po.received_quantity),
            'order_date': po.order_date.strftime('%Y-%m-%d'),
            'payment_due_date': po.payment_due_date.strftime('%Y-%m-%d') if po.payment_due_date else '',
            'expected_date': po.expected_date.strftime('%Y-%m-%d') if po.expected_date else '',
            'status': po.status,
            'status_display': po.get_status_display(),
            'creator_name': po.creator.name if po.creator else '',
            'create_time': po.create_time.strftime('%Y-%m-%d %H:%M:%S'),
        } for po in queryset]

        return JsonResponse({'code': 0, 'msg': 'success',
                            'data': data, 'count': count})

    def get(self, request, pk):
        order = get_object_or_404(
            PurchaseOrder.objects.select_related('supplier', 'warehouse', 'creator'), pk=pk)
        return JsonResponse({
            'code': 0,
            'msg': 'success',
            'data': {
                'id': order.id,
                'code': order.code,
                'order_type': order.order_type,
                'supplier_id': order.supplier_id,
                'warehouse_id': order.warehouse_id,
                'order_date': order.order_date.isoformat(),
                'payment_due_date': order.payment_due_date.isoformat() if order.payment_due_date else '',
                'expected_date': order.expected_date.isoformat() if order.expected_date else '',
                'total_quantity': float(order.total_quantity),
                'total_amount': float(order.total_amount),
                'received_quantity': float(order.received_quantity),
                'received_amount': float(order.received_amount),
                'status': order.status,
                'contact_person': order.contact_person,
                'contact_phone': order.contact_phone,
                'delivery_address': order.delivery_address,
                'payment_terms': order.payment_terms,
                'remark': order.remark,
                'items': [{
                    'id': item.id,
                    'item_id': item.item_id,
                    'item_code': item.item.code,
                    'item_name': item.item.name,
                    'quantity': float(item.quantity),
                    'unit_price': float(item.unit_price),
                    'amount': float(item.amount),
                    'received_quantity': float(item.received_quantity),
                    'expected_date': item.expected_date.isoformat() if item.expected_date else '',
                } for item in order.items.select_related('item')],
            },
        })

    @transaction.atomic
    def create(self, request):
        try:
            data = json.loads(request.body or '{}')
            items_data = data.pop('items', [])
            if not items_data:
                return JsonResponse({'code': 1, 'msg': '采购订单至少需要一条明细'})
            order_date = parse_date(str(data.get('order_date') or '')) or timezone.now().date()
            payment_due_date_text = str(data.get('payment_due_date') or '').strip()
            payment_due_date = parse_date(payment_due_date_text) if payment_due_date_text else None
            if payment_due_date_text and payment_due_date is None:
                return JsonResponse({'code': 1, 'msg': '付款到期日格式无效'})
            if payment_due_date and payment_due_date < order_date:
                return JsonResponse({'code': 1, 'msg': '付款到期日不能早于订单日期'})
            order = PurchaseOrder.objects.create(
                code=data.get('code') or generate_code('PO'),
                order_type=data.get('order_type', 'standard'),
                trade_term=data.get('trade_term', '').strip().upper(),
                supplier_id=data['supplier_id'],
                warehouse_id=data.get('warehouse_id') or None,
                order_date=order_date,
                payment_due_date=payment_due_date,
                expected_date=data.get('expected_date') or None,
                creator=get_request_admin(request),
                contact_person=data.get('contact_person', ''),
                contact_phone=data.get('contact_phone', ''),
                delivery_address=data.get('delivery_address', ''),
                payment_terms=data.get('payment_terms', ''),
                remark=data.get('remark', ''),
            )
            total_quantity = Decimal('0')
            total_amount = Decimal('0')
            for item_data in items_data:
                quantity = Decimal(str(item_data.get('quantity') or '0'))
                unit_price = Decimal(str(item_data.get('unit_price') or '0'))
                if not quantity.is_finite() or quantity <= 0:
                    raise ValueError('采购数量必须大于 0')
                if not unit_price.is_finite() or unit_price < 0:
                    raise ValueError('采购单价必须是非负数字')
                amount = quantity * unit_price
                PurchaseOrderItem.objects.create(
                    purchase_order=order, item_id=item_data['item_id'],
                    quantity=quantity, unit_price=unit_price, amount=amount,
                    unit_cost=unit_price, tax_rate=item_data.get('tax_rate') or 0,
                    tax_amount=item_data.get('tax_amount') or 0,
                    expected_date=item_data.get('expected_date') or None,
                    remark=item_data.get('remark', ''),
                )
                total_quantity += quantity
                total_amount += amount
            order.total_quantity = total_quantity
            order.total_amount = total_amount
            order.save(update_fields=['total_quantity', 'total_amount'])
            if order.trade_term and order.trade_term != 'CIF':
                CargoInsuranceTask.objects.create(
                    purchase_order=order, trade_term=order.trade_term,
                    assignee=get_request_admin(request),
                )
            from apps.finance.services import FinanceLinkageService

            FinanceLinkageService.ensure_purchase_order_payable(order)
            return JsonResponse({'code': 0, 'msg': '创建成功', 'data': {'id': order.id}})
        except (KeyError, ValueError, TypeError, InvalidOperation, ValidationError, IntegrityError) as exc:
            transaction.set_rollback(True)
            return JsonResponse({'code': 1, 'msg': str(exc)})

    @transaction.atomic
    def check(self, request, pk):
        order = get_object_or_404(PurchaseOrder.objects.select_for_update(), pk=pk)
        if CargoInsuranceTask.objects.filter(
            purchase_order=order, status__in=['pending', 'rejected']
        ).exists():
            return JsonResponse({'code': 1, 'msg': '采购保险待办未完成，不能继续收货'})
        if order.status not in [1, 2, 3]:
            return JsonResponse({'code': 1, 'msg': '当前采购订单不能继续收货'})
        if not order.warehouse_id:
            return JsonResponse({'code': 1, 'msg': '采购订单未指定收货仓库'})
        data = get_request_data(request)
        selected_items = data.get('items') or []
        order_items = {
            item.id: item for item in order.items.select_for_update().select_related('item')}
        if selected_items:
            receipt_items = []
            for selected in selected_items:
                order_item = order_items.get(int(selected.get('purchase_order_item_id') or 0))
                if not order_item:
                    raise ValueError('收货明细不属于当前采购订单')
                quantity = Decimal(str(selected.get('quantity') or '0'))
                if quantity <= 0 or quantity > order_item.quantity - order_item.received_quantity:
                    raise ValueError(f'物料 {order_item.item.code} 的本次收货数量无效')
                receipt_items.append((order_item, quantity, selected))
        else:
            receipt_items = [
                (item, item.quantity - item.received_quantity, {}) for item in order_items.values()
                if item.quantity > item.received_quantity]
        if not receipt_items:
            return JsonResponse({'code': 1, 'msg': '采购订单已全部收货'})

        total_quantity = sum((item[1] for item in receipt_items), Decimal('0'))
        total_amount = sum(
            (item[1] * (item[2].get('unit_cost') or item[0].unit_cost or item[0].unit_price)
             for item in receipt_items), Decimal('0'))
        stock_in = StockIn.objects.create(
            code=generate_code(f'IN{order.id}'), stock_in_type='purchase',
            warehouse=order.warehouse, supplier=order.supplier,
            purchase_order=order, total_quantity=total_quantity,
            total_amount=total_amount, remark=f'由采购订单 {order.code} 自动生成',
        )
        for item, quantity, selected in receipt_items:
            unit_cost = Decimal(str(selected.get('unit_cost') or item.unit_cost or item.unit_price))
            batch_number = selected.get('batch_number') or f'{order.code}-{item.id}'
            StockInItem.objects.create(
                stock_in=stock_in, item=item.item, batch_number=batch_number,
                quantity=quantity, unit_cost=unit_cost,
                amount=quantity * unit_cost, purchase_order_item=item,
                location_id=selected.get('location_id') or None,
                production_date=selected.get('production_date') or None,
                expiry_date=selected.get('expiry_date') or None,
                remark=f'采购订单明细 {item.id}',
            )
        update_fields = []
        if order.status == 1:
            order.status = 2
            order.checker = get_request_admin(request)
            order.check_time = timezone.now()
            update_fields = ['status', 'checker', 'check_time']
        if update_fields:
            order.save(update_fields=update_fields)
        return JsonResponse({'code': 0, 'msg': '已生成待审核收货入库单', 'data': {'stock_in_id': stock_in.id}})


class PurchaseReturnView(InventoryMixin):
    @transaction.atomic
    def create(self, request):
        try:
            data = get_request_data(request)
            stock_in = get_object_or_404(
                StockIn.objects.select_for_update().select_related('warehouse'),
                pk=data.get('stock_in_id'), status=3)
            if stock_in.stock_in_type != 'purchase':
                return JsonResponse({'code': 1, 'msg': '只能从已入库的采购入库单创建采购退货'})
            items_data = data.get('items') or []
            if not items_data:
                return JsonResponse({'code': 1, 'msg': '请填写采购退货明细'})

            source_items = {
                item.id: item for item in stock_in.items.select_for_update().select_related('item')}
            return_items = []
            for item_data in items_data:
                source_item = source_items.get(int(item_data.get('stock_in_item_id') or 0))
                if not source_item:
                    raise ValueError('退货明细不属于来源入库单')
                quantity = Decimal(str(item_data.get('quantity') or '0'))
                returned_quantity = StockOutItem.objects.filter(
                    return_stock_in_item=source_item,
                    stock_out__status__in=[1, 2, 3],
                ).aggregate(total=Sum('quantity'))['total'] or Decimal('0')
                if quantity <= 0 or quantity + returned_quantity > source_item.quantity:
                    raise ValueError(f'物料 {source_item.item.code} 的退货数量超过可退数量')
                return_items.append((source_item, quantity, item_data))

            stock_out = StockOut.objects.create(
                code=generate_code(f'PROUT{stock_in.id}'),
                stock_out_type='purchase_return',
                warehouse=stock_in.warehouse,
                return_stock_in=stock_in,
                total_quantity=sum((item[1] for item in return_items), Decimal('0')),
                total_amount=sum((item[1] * item[0].unit_cost for item in return_items), Decimal('0')),
                remark=data.get('remark') or f'由采购入库单 {stock_in.code} 创建退货',
            )
            for source_item, quantity, item_data in return_items:
                StockOutItem.objects.create(
                    stock_out=stock_out,
                    item=source_item.item,
                    location_id=item_data.get('location_id') or source_item.location_id,
                    batch_number=source_item.batch_number,
                    quantity=quantity,
                    unit_cost=source_item.unit_cost,
                    amount=quantity * source_item.unit_cost,
                    return_stock_in_item=source_item,
                    remark=item_data.get('remark') or f'采购退货来源入库明细 {source_item.id}',
                )
            return JsonResponse({'code': 0, 'msg': '已生成待审核采购退货出库单', 'data': {'stock_out_id': stock_out.id}})
        except Exception as exc:
            transaction.set_rollback(True)
            return JsonResponse({'code': 1, 'msg': str(exc)})


class SalesOrderView(InventoryMixin):
    def list(self, request):
        queryset = SalesOrder.objects.select_related(
            'customer', 'warehouse', 'creator').all()

        status = request.GET.get('status')

        if status:
            queryset = queryset.filter(status=status)

        queryset, count = self.paginate_queryset(request, queryset)

        data = [{
            'id': so.id,
            'code': so.code,
            'order_type': so.order_type,
            'trade_term': so.trade_term,
            'order_type_display': so.get_order_type_display(),
            'customer_id': so.customer_id,
            'customer_name': so.customer.name,
            'warehouse_id': so.warehouse_id,
            'warehouse_name': so.warehouse.name if so.warehouse else '',
            'total_amount': str(so.total_amount),
            'total_quantity': str(so.total_quantity),
            'shipped_amount': str(so.shipped_amount),
            'shipped_quantity': str(so.shipped_quantity),
            'order_date': so.order_date.strftime('%Y-%m-%d'),
            'expected_date': so.expected_date.strftime('%Y-%m-%d') if so.expected_date else '',
            'status': so.status,
            'status_display': so.get_status_display(),
            'creator_name': so.creator.name if so.creator else '',
            'create_time': so.create_time.strftime('%Y-%m-%d %H:%M:%S'),
        } for so in queryset]

        return JsonResponse({'code': 0, 'msg': 'success',
                            'data': data, 'count': count})

    def get(self, request, pk):
        order = get_object_or_404(
            SalesOrder.objects.select_related('customer', 'warehouse', 'creator'), pk=pk)
        return JsonResponse({
            'code': 0,
            'msg': 'success',
            'data': {
                'id': order.id,
                'code': order.code,
                'order_type': order.order_type,
                'trade_term': order.trade_term,
                'customer_id': order.customer_id,
                'warehouse_id': order.warehouse_id,
                'order_date': order.order_date.isoformat(),
                'expected_date': order.expected_date.isoformat() if order.expected_date else '',
                'total_quantity': float(order.total_quantity),
                'total_amount': float(order.total_amount),
                'shipped_quantity': float(order.shipped_quantity),
                'shipped_amount': float(order.shipped_amount),
                'discount_amount': float(order.discount_amount),
                'status': order.status,
                'contact_person': order.contact_person,
                'contact_phone': order.contact_phone,
                'shipping_address': order.shipping_address,
                'payment_terms': order.payment_terms,
                'remark': order.remark,
                'items': [{
                    'id': item.id,
                    'item_id': item.item_id,
                    'item_code': item.item.code,
                    'item_name': item.item.name,
                    'batch_number': item.batch_number,
                    'quantity': float(item.quantity),
                    'unit_price': float(item.unit_price),
                    'amount': float(item.amount),
                    'discount_rate': float(item.discount_rate),
                    'shipped_quantity': float(item.shipped_quantity),
                    'expected_date': item.expected_date.isoformat() if item.expected_date else '',
                } for item in order.items.select_related('item')],
                'trace': json.loads(json.dumps(get_sales_order_trace(order), default=str)),
            },
        })

    @transaction.atomic
    def create(self, request):
        try:
            data = json.loads(request.body or '{}')
            items_data = data.pop('items', [])
            if not items_data:
                return JsonResponse({'code': 1, 'msg': '销售订单至少需要一条明细'})
            order = SalesOrder.objects.create(
                code=data.get('code') or generate_code('SO'),
                order_type=data.get('order_type', 'standard'),
                trade_term=data.get('trade_term', '').strip().upper(),
                customer_id=data['customer_id'], warehouse_id=data.get('warehouse_id') or None,
                contract_id=data.get('contract_id') or None,
                order_date=data.get('order_date') or timezone.now().date(),
                expected_date=data.get('expected_date') or None,
                creator=get_request_admin(request),
                contact_person=data.get('contact_person', ''), contact_phone=data.get('contact_phone', ''),
                shipping_address=data.get('shipping_address', ''), payment_terms=data.get('payment_terms', ''),
                discount_amount=data.get('discount_amount') or 0, tax_amount=data.get('tax_amount') or 0,
                remark=data.get('remark', ''),
            )
            total_quantity = Decimal('0')
            total_amount = Decimal('0')
            for item_data in items_data:
                quantity = Decimal(str(item_data.get('quantity') or '0'))
                unit_price = Decimal(str(item_data.get('unit_price') or '0'))
                if not quantity.is_finite() or quantity <= 0:
                    raise ValueError('销售数量必须大于 0')
                if not unit_price.is_finite() or unit_price < 0:
                    raise ValueError('销售单价必须是非负数字')
                amount = quantity * unit_price
                SalesOrderItem.objects.create(
                    sales_order=order, item_id=item_data['item_id'], quantity=quantity,
                    batch_number=item_data.get('batch_number', ''), unit_price=unit_price,
                    amount=amount, unit_cost=item_data.get('unit_cost') or 0,
                    tax_rate=item_data.get('tax_rate') or 0, tax_amount=item_data.get('tax_amount') or 0,
                    discount_rate=item_data.get('discount_rate') or 0,
                    expected_date=item_data.get('expected_date') or None, remark=item_data.get('remark', ''),
                )
                total_quantity += quantity
                total_amount += amount
            order.total_quantity = total_quantity
            order.total_amount = total_amount
            order.save(update_fields=['total_quantity', 'total_amount'])
            if order.trade_term and order.trade_term != 'CIF':
                CargoInsuranceTask.objects.create(
                    sales_order=order, trade_term=order.trade_term,
                    assignee=get_request_admin(request),
                )
            return JsonResponse({'code': 0, 'msg': '创建成功', 'data': {'id': order.id}})
        except (KeyError, ValueError, TypeError, InvalidOperation, ValidationError, IntegrityError) as exc:
            transaction.set_rollback(True)
            return JsonResponse({'code': 1, 'msg': str(exc)})

    @transaction.atomic
    def check(self, request, pk):
        order = get_object_or_404(SalesOrder.objects.select_for_update(), pk=pk)
        if CargoInsuranceTask.objects.filter(
            sales_order=order, status__in=['pending', 'rejected']
        ).exists():
            return JsonResponse({'code': 1, 'msg': '销售保险待办未完成，不能继续发货'})
        if order.status not in [1, 2, 3]:
            return JsonResponse({'code': 1, 'msg': '当前销售订单不能继续发货'})
        if not order.warehouse_id:
            return JsonResponse({'code': 1, 'msg': '销售订单未指定发货仓库'})
        data = get_request_data(request)
        selected_items = data.get('items') or []
        order_items = {
            item.id: item for item in order.items.select_for_update().select_related('item')}
        if selected_items:
            shipment_items = []
            for selected in selected_items:
                order_item = order_items.get(int(selected.get('sales_order_item_id') or 0))
                if not order_item:
                    raise ValueError('发货明细不属于当前销售订单')
                quantity = Decimal(str(selected.get('quantity') or '0'))
                if quantity <= 0 or quantity > order_item.quantity - order_item.shipped_quantity:
                    raise ValueError(f'物料 {order_item.item.code} 的本次发货数量无效')
                shipment_items.append((order_item, quantity, selected))
        else:
            shipment_items = [
                (item, item.quantity - item.shipped_quantity, {}) for item in order_items.values()
                if item.quantity > item.shipped_quantity]
        if not shipment_items:
            return JsonResponse({'code': 1, 'msg': '销售订单已全部发货'})

        for item, quantity, selected in shipment_items:
            from apps.customer.credit_control import validate_order_credit
            try:
                validate_order_credit(order.customer, quantity * item.unit_price)
            except ValidationError as exc:
                return JsonResponse({'code': 1, 'msg': str(exc)})
            batch_number = selected.get('batch_number') or item.batch_number
            if not batch_number:
                return JsonResponse({'code': 1, 'msg': f'物料 {item.item.code} 未指定出库批次'})
            inventory = Inventory.objects.select_for_update().filter(
                item=item.item, warehouse=order.warehouse,
                location_id=selected.get('location_id') or None,
                batch_number=batch_number,
            ).first()
            if not inventory or inventory.available_quantity < quantity:
                return JsonResponse({'code': 1, 'msg': f'物料 {item.item.code} 的指定批次可用库存不足'})

        total_quantity = sum((item[1] for item in shipment_items), Decimal('0'))
        total_amount = sum((item[1] * item[0].unit_price for item in shipment_items), Decimal('0'))
        stock_out = StockOut.objects.create(
            code=generate_code(f'OUT{order.id}'), stock_out_type='sale', warehouse=order.warehouse,
            customer=order.customer, sales_order=order, total_quantity=total_quantity,
            total_amount=total_amount, remark=f'由销售订单 {order.code} 自动生成',
        )
        for item, quantity, selected in shipment_items:
            batch_number = selected.get('batch_number') or item.batch_number
            location_id = selected.get('location_id') or None
            inventory = Inventory.objects.select_for_update().get(
                item=item.item, warehouse=order.warehouse,
                location_id=location_id, batch_number=batch_number)
            inventory.locked_quantity += quantity
            inventory.last_movement_date = timezone.now()
            inventory.save()
            StockOutItem.objects.create(
                stock_out=stock_out, item=item.item, batch_number=batch_number,
                location_id=location_id, quantity=quantity, unit_cost=inventory.unit_cost,
                amount=quantity * inventory.unit_cost,
                sales_order_item=item,
                remark=f'销售订单明细 {item.id}',
            )
        if order.status == 1:
            order.status = 2
            order.checker = get_request_admin(request)
            order.check_time = timezone.now()
            order.save(update_fields=['status', 'checker', 'check_time'])
        return JsonResponse({'code': 0, 'msg': '已生成待审核发货出库单并预占库存', 'data': {'stock_out_id': stock_out.id}})


class SalesOrderTraceView(InventoryMixin):
    def get(self, request, pk):
        order = get_object_or_404(SalesOrder, pk=pk)
        trace = get_sales_order_trace(order)
        return JsonResponse({'code': 0, 'msg': 'success', 'data': json.loads(json.dumps(trace, default=str))})


class ShipmentStatusView(InventoryMixin):
    @transaction.atomic
    def update(self, request, pk):
        try:
            shipment = get_object_or_404(Shipment.objects.select_for_update(), pk=pk)
            shipment = update_shipment(shipment, get_request_admin(request), **get_request_data(request))
            return JsonResponse({'code': 0, 'msg': '运输阶段已更新', 'data': {'id': shipment.id}})
        except (TypeError, ValueError, ValidationError) as exc:
            return JsonResponse({'code': 1, 'msg': str(exc)})


class SalesReturnView(InventoryMixin):
    @transaction.atomic
    def create(self, request):
        try:
            data = get_request_data(request)
            stock_out = get_object_or_404(
                StockOut.objects.select_for_update().select_related('warehouse'),
                pk=data.get('stock_out_id'), status=3)
            if stock_out.stock_out_type != 'sale':
                return JsonResponse({'code': 1, 'msg': '只能从已出库的销售出库单创建销售退货'})
            items_data = data.get('items') or []
            if not items_data:
                return JsonResponse({'code': 1, 'msg': '请填写销售退货明细'})

            source_items = {
                item.id: item for item in stock_out.items.select_for_update().select_related('item')}
            return_items = []
            for item_data in items_data:
                source_item = source_items.get(int(item_data.get('stock_out_item_id') or 0))
                if not source_item:
                    raise ValueError('退货明细不属于来源出库单')
                quantity = Decimal(str(item_data.get('quantity') or '0'))
                returned_quantity = StockInItem.objects.filter(
                    return_stock_out_item=source_item,
                    stock_in__status__in=[1, 2, 3],
                ).aggregate(total=Sum('quantity'))['total'] or Decimal('0')
                if quantity <= 0 or quantity + returned_quantity > source_item.quantity:
                    raise ValueError(f'物料 {source_item.item.code} 的退货数量超过可退数量')
                return_items.append((source_item, quantity, item_data))

            stock_in = StockIn.objects.create(
                code=generate_code(f'SRIN{stock_out.id}'),
                stock_in_type='return',
                warehouse=stock_out.warehouse,
                return_stock_out=stock_out,
                total_quantity=sum((item[1] for item in return_items), Decimal('0')),
                total_amount=sum((item[1] * item[0].unit_cost for item in return_items), Decimal('0')),
                remark=data.get('remark') or f'由销售出库单 {stock_out.code} 创建退货',
            )
            for source_item, quantity, item_data in return_items:
                StockInItem.objects.create(
                    stock_in=stock_in,
                    item=source_item.item,
                    location_id=item_data.get('location_id') or source_item.location_id,
                    batch_number=source_item.batch_number,
                    quantity=quantity,
                    unit_cost=source_item.unit_cost,
                    amount=quantity * source_item.unit_cost,
                    return_stock_out_item=source_item,
                    remark=item_data.get('remark') or f'销售退货来源出库明细 {source_item.id}',
                )
            return JsonResponse({'code': 0, 'msg': '已生成待审核销售退货入库单', 'data': {'stock_in_id': stock_in.id}})
        except Exception as exc:
            transaction.set_rollback(True)
            return JsonResponse({'code': 1, 'msg': str(exc)})


class LogisticsChargeBillView(InventoryMixin):
    @staticmethod
    def serialize(bill):
        return {
            'id': bill.id,
            'code': bill.code,
            'warehouse_id': bill.warehouse_id,
            'warehouse_name': bill.warehouse.name,
            'customer_id': bill.customer_id,
            'customer_name': bill.customer.name if bill.customer else '',
            'sales_order_id': bill.sales_order_id,
            'sales_order_code': bill.sales_order.code if bill.sales_order else '',
            'delivery_note_id': bill.delivery_note_id,
            'delivery_note_code': bill.delivery_note.code if bill.delivery_note else '',
            'fee_type': bill.fee_type,
            'fee_type_display': dict(WarehouseFeeRule.FEE_TYPE_CHOICES).get(bill.fee_type, bill.fee_type),
            'period_start': bill.period_start.isoformat(),
            'period_end': bill.period_end.isoformat(),
            'quantity': str(bill.quantity),
            'billable_days': bill.billable_days,
            'unit_price': str(bill.unit_price),
            'amount': str(bill.amount),
            'status': bill.status,
            'status_display': bill.get_status_display(),
            'exception_reason': bill.exception_reason,
            'created_by': bill.created_by.username if bill.created_by else '',
            'confirmed_at': bill.confirmed_at.isoformat() if bill.confirmed_at else '',
        }

    def list(self, request):
        try:
            queryset = filter_logistics_charge_bills(request.GET)
            summary = queryset.aggregate(
                total_amount=Sum('amount'),
                pending_amount=Sum('amount', filter=Q(status='pending')),
                confirmed_amount=Sum('amount', filter=Q(status='confirmed')),
                closed_amount=Sum('amount', filter=Q(status='closed')),
            )
            by_fee_type = queryset.values('fee_type').annotate(
                count=Count('id'), amount=Sum('amount')
            ).order_by('fee_type')
            by_warehouse = queryset.values(
                'warehouse_id', 'warehouse__name'
            ).annotate(count=Count('id'), amount=Sum('amount')).order_by('warehouse__name')
            page_queryset, count = self.paginate_queryset(request, queryset)
            data = [self.serialize(bill) for bill in page_queryset]
            return JsonResponse({
                'code': 0,
                'msg': 'success',
                'count': count,
                'data': data,
                'summary': {
                    'total_count': count,
                    'total_amount': str(summary['total_amount'] or 0),
                    'pending_amount': str(summary['pending_amount'] or 0),
                    'confirmed_amount': str(summary['confirmed_amount'] or 0),
                    'closed_amount': str(summary['closed_amount'] or 0),
                    'by_fee_type': [
                        {'fee_type': row['fee_type'],
                         'fee_type_display': dict(WarehouseFeeRule.FEE_TYPE_CHOICES).get(row['fee_type'], row['fee_type']),
                         'count': row['count'], 'amount': str(row['amount'] or 0)}
                        for row in by_fee_type
                    ],
                    'by_warehouse': [
                        {'warehouse_id': row['warehouse_id'], 'warehouse_name': row['warehouse__name'],
                         'count': row['count'], 'amount': str(row['amount'] or 0)}
                        for row in by_warehouse
                    ],
                },
            })
        except ValidationError as exc:
            return JsonResponse({'code': 1, 'msg': '; '.join(exc.messages)})

    def export(self, request):
        try:
            bills = filter_logistics_charge_bills(request.GET)
        except ValidationError as exc:
            return JsonResponse({'code': 1, 'msg': '; '.join(exc.messages)}, status=400)
        response = HttpResponse(content_type='text/csv; charset=utf-8')
        response['Content-Disposition'] = 'attachment; filename="logistics-charge-bills.csv"'
        response.write('﻿')
        writer = csv.writer(response)
        writer.writerow(['账单号', '仓库/港口', '客户', '销售订单', '送货单', '费用类型', '计费期间', '数量', '计费天数', '单价', '金额', '状态'])
        for bill in bills:
            row = [
                bill.code, bill.warehouse.name, bill.customer.name if bill.customer else '',
                bill.sales_order.code if bill.sales_order else '', bill.delivery_note.code if bill.delivery_note else '',
                dict(WarehouseFeeRule.FEE_TYPE_CHOICES).get(bill.fee_type, bill.fee_type),
                f'{bill.period_start} 至 {bill.period_end}', bill.quantity,
                bill.billable_days, bill.unit_price, bill.amount, bill.get_status_display(),
            ]
            writer.writerow([csv_safe_cell(value) if index in (0, 1, 2, 3, 4, 5, 6, 11) else value
                             for index, value in enumerate(row)])
        return response


class DeliveryNoteFeeImportView(InventoryMixin):
    FEE_NAMES = {
        '仓储': 'storage', '仓储费': 'storage', '运输': 'transport', '运输费': 'transport',
        '港建': 'port_construction', '港建费': 'port_construction',
        '海运': 'sea_freight', '海运费': 'sea_freight',
        '报关': 'customs', '报关费': 'customs', '其他': 'other', '其他费用': 'other',
    }
    HEADERS = {'送货单编码': 'delivery_note', '送货单号': 'delivery_note', '费用项目': 'fee_name', '费用名称': 'fee_name', '金额': 'amount'}

    def list(self, request):
        queryset = DeliveryNoteFee.objects.select_related('delivery_note', 'created_by', 'confirmed_by')
        status = request.GET.get('status', '').strip()
        if status:
            if status not in dict(DeliveryNoteFee.STATUS_CHOICES):
                return JsonResponse({'code': 1, 'msg': '费用确认状态无效'})
            queryset = queryset.filter(status=status)
        rows, count = self.paginate_queryset(request, queryset)
        return JsonResponse({'code': 0, 'msg': 'success', 'count': count, 'data': [{
            'id': row.id, 'source_file': row.source_file, 'source_row': row.source_row,
            'delivery_note_code': row.delivery_note.code if row.delivery_note else row.raw_delivery_note_code,
            'fee_name': dict(DeliveryNoteFee.FEE_TYPE_CHOICES).get(row.fee_type, row.raw_fee_name),
            'fee_type': row.fee_type,
            'amount': str(row.amount) if row.amount is not None else row.raw_amount,
            'status': row.status, 'status_display': row.get_status_display(),
            'exception_reason': row.exception_reason,
        } for row in rows]})

    @transaction.atomic
    def import_file(self, request):
        upload = request.FILES.get('file')
        if not upload or not upload.name.lower().endswith('.xlsx') or upload.size > 10 * 1024 * 1024:
            return JsonResponse({'code': 1, 'msg': '请上传不超过10MB的.xlsx物流费用模板'})
        content = upload.read()
        digest = hashlib.sha256(content).hexdigest()
        if DeliveryNoteFee.objects.filter(import_hash=digest).exists():
            return JsonResponse({'code': 0, 'msg': '该文件已导入，未重复创建费用', 'data': {'duplicate': True}})
        try:
            sheet = load_workbook(BytesIO(content), read_only=True, data_only=True).active
            headings = [str(cell.value or '').strip() for cell in next(sheet.iter_rows(min_row=1, max_row=1))]
            columns = {self.HEADERS[name]: index for index, name in enumerate(headings) if name in self.HEADERS}
            if set(columns) != {'delivery_note', 'fee_name', 'amount'} or len(columns) != 3:
                raise ValueError('模板表头必须包含送货单编码、费用项目、金额')
            staged = []
            for row_number, cells in enumerate(sheet.iter_rows(min_row=2, values_only=True), start=2):
                if row_number > 10001:
                    raise ValueError('单个模板最多导入10000条费用明细')
                if not any(value is not None and str(value).strip() for value in cells):
                    continue
                code = str(cells[columns['delivery_note']] or '').strip()
                fee_name = str(cells[columns['fee_name']] or '').strip()
                raw_amount = str(cells[columns['amount']] if cells[columns['amount']] is not None else '').strip()
                reasons = []
                note = DeliveryNote.objects.filter(code=code).first() if code else None
                if not code:
                    reasons.append('缺少送货单编码')
                elif not note:
                    reasons.append('送货单编码无法关联')
                fee_type = self.FEE_NAMES.get(fee_name)
                if not fee_name:
                    reasons.append('缺少费用项目')
                elif not fee_type:
                    reasons.append('费用项目无法匹配')
                try:
                    amount = Decimal(raw_amount)
                    if not amount.is_finite() or amount <= 0:
                        raise InvalidOperation
                    amount = amount.quantize(Decimal('0.01'))
                except (InvalidOperation, ValueError):
                    amount = None
                    reasons.append('金额缺失或无效')
                staged.append(DeliveryNoteFee(
                    import_hash=digest, source_row=row_number, source_file=upload.name[:255],
                    raw_delivery_note_code=code, raw_fee_name=fee_name, raw_amount=raw_amount,
                    delivery_note=note, fee_type=fee_type or '', amount=amount,
                    status='exception' if reasons else 'pending', exception_reason='；'.join(reasons),
                    created_by=get_request_admin(request),
                ))
            if not staged:
                raise ValueError('模板中没有可导入的费用明细')
            try:
                with transaction.atomic():
                    DeliveryNoteFee.objects.bulk_create(staged)
            except IntegrityError:
                if DeliveryNoteFee.objects.filter(import_hash=digest).exists():
                    return JsonResponse({'code': 0, 'msg': '该文件已导入，未重复创建费用', 'data': {'duplicate': True}})
                raise
            return JsonResponse({'code': 0, 'msg': '费用明细已导入待确认', 'data': {
                'total': len(staged), 'pending': sum(row.status == 'pending' for row in staged),
                'exception': sum(row.status == 'exception' for row in staged),
            }})
        except (ValueError, InvalidOperation, OSError, StopIteration, InvalidFileException, zipfile.BadZipFile) as exc:
            return JsonResponse({'code': 1, 'msg': str(exc) or '无法读取.xlsx文件'})

    @transaction.atomic
    def confirm(self, request, pk):
        try:
            row = DeliveryNoteFee.objects.select_for_update().get(pk=pk)
            data = get_request_data(request)
            note_id = data.get('delivery_note_id') or row.delivery_note_id
            fee_type = data.get('fee_type') or row.fee_type
            try:
                amount = Decimal(str(data.get('amount') or row.amount))
                note = DeliveryNote.objects.get(pk=note_id) if note_id else DeliveryNote.objects.get(
                    code=str(data.get('delivery_note_code') or '').strip())
            except (InvalidOperation, TypeError, ValueError, DeliveryNote.DoesNotExist):
                raise ValidationError('必须关联有效送货单并填写有效金额')
            if not amount.is_finite() or amount <= 0 or fee_type not in dict(DeliveryNoteFee.FEE_TYPE_CHOICES):
                raise ValidationError('费用类型或金额无效')
            row.delivery_note = note
            row.fee_type = fee_type
            row.amount = amount.quantize(Decimal('0.01'))
            row.status = 'confirmed'
            row.exception_reason = ''
            row.confirmed_by = get_request_admin(request)
            row.confirmed_at = timezone.now()
            row.save(update_fields=['delivery_note', 'fee_type', 'amount', 'status', 'exception_reason', 'confirmed_by', 'confirmed_at', 'update_time'])
            return JsonResponse({'code': 0, 'msg': '物流费用明细已确认', 'data': {'id': row.id}})
        except (DeliveryNoteFee.DoesNotExist, ValidationError, ValueError) as exc:
            return JsonResponse({'code': 1, 'msg': str(exc)})


class FulfillmentView(InventoryMixin):
    @transaction.atomic
    def confirm_delivery_receipt(self, request, pk):
        note = get_object_or_404(DeliveryNote.objects.select_for_update(), pk=pk)
        if note.status != 'delivered':
            return JsonResponse({'code': 1, 'msg': '送货完成后才能归档客户收货确认'})
        upload = request.FILES.get('file')
        if not upload or upload.size > 20 * 1024 * 1024:
            return JsonResponse({'code': 1, 'msg': '请上传不超过20MB的客户收货确认文件'})
        if not upload.name.lower().endswith(('.pdf', '.jpg', '.jpeg', '.png')):
            return JsonResponse({'code': 1, 'msg': '收货确认仅支持 PDF、JPG 或 PNG 文件'})
        confirmed_date = parse_date(request.POST.get('confirmed_date', ''))
        if not confirmed_date:
            return JsonResponse({'code': 1, 'msg': '请填写有效的收货确认日期'})
        note.customer_receipt_file = upload
        note.customer_receipt_date = confirmed_date
        note.save(update_fields=['customer_receipt_file', 'customer_receipt_date', 'update_time'])
        return JsonResponse({'code': 0, 'msg': '客户收货确认已归档', 'data': {'delivery_note_id': note.id}})

    @transaction.atomic
    def complete_insurance(self, request, pk):
        try:
            task = get_object_or_404(CargoInsuranceTask.objects.select_for_update(), pk=pk)
            data = get_request_data(request)
            complete_insurance_task(task, data.get('policy_reference'), get_request_admin(request))
            return JsonResponse({'code': 0, 'msg': '保险信息已确认', 'data': {'id': task.id}})
        except (TypeError, ValueError, ValidationError) as exc:
            return JsonResponse({'code': 1, 'msg': str(exc)})

    @transaction.atomic
    def create_purchase_flow(self, request):
        try:
            data = get_request_data(request)
            line = PurchaseOrderItem.objects.select_for_update().get(pk=data['purchase_order_item_id'])
            if data.get('return_stock_out_id'):
                data['return_stock_out'] = StockOut.objects.get(pk=data.pop('return_stock_out_id'))
            data.pop('purchase_order_item_id')
            flow = create_purchase_flow(line, handler=get_request_admin(request), **data)
            return JsonResponse({'code': 0, 'msg': '采购流向已记录', 'data': {'id': flow.id, 'flow_id': flow.flow_id}})
        except (KeyError, TypeError, ValueError, ValidationError, PurchaseOrderItem.DoesNotExist, StockOut.DoesNotExist) as exc:
            return JsonResponse({'code': 1, 'msg': str(exc)})

    @transaction.atomic
    def create_allocation(self, request):
        try:
            data = get_request_data(request)
            sales_item = SalesOrderItem.objects.select_for_update().select_related('sales_order__customer').get(pk=data['sales_order_item_id'])
            stock_item = StockInItem.objects.select_for_update().select_related('stock_in').get(pk=data['stock_in_item_id'])
            from apps.customer.credit_control import customer_has_overdue_receivable
            if customer_has_overdue_receivable(sales_item.sales_order.customer):
                from apps.inventory.fulfillment import submit_overdue_fulfillment_request
                approval_request = submit_overdue_fulfillment_request(
                    sales_item, stock_item, data['quantity'], get_request_admin(request),
                )
                from apps.approval.models import Approval
                approval = Approval.objects.get(
                    business_type='overdue_fulfillment', business_id=approval_request.pk,
                )
                return JsonResponse({
                    'code': 0, 'msg': '客户存在逾期应收，已提交业务经理审批',
                    'data': {'status': 'pending_approval', 'request_id': approval_request.pk, 'approval_id': approval.pk},
                }, status=202)
            allocation = allocate_cargo(
                sales_item,
                stock_item,
                data['quantity'], data.get('note', ''),
            )
            return JsonResponse({'code': 0, 'msg': '配货成功', 'data': {'id': allocation.id, 'allocation_id': allocation.allocation_id}})
        except (KeyError, TypeError, ValueError, ValidationError, SalesOrderItem.DoesNotExist, StockInItem.DoesNotExist) as exc:
            return JsonResponse({'code': 1, 'msg': str(exc)})

    @transaction.atomic
    def create_shipment(self, request):
        try:
            data = get_request_data(request)
            items = [
                (CargoAllocation.objects.select_for_update().get(pk=row['allocation_id']), row['quantity'])
                for row in data.pop('items', [])
            ]
            shipment = create_shipment(
                SalesOrder.objects.select_for_update().get(pk=data.pop('sales_order_id')),
                data.pop('code'), items, **data,
            )
            return JsonResponse({'code': 0, 'msg': '运输任务已创建', 'data': {'id': shipment.id}})
        except (KeyError, TypeError, ValueError, ValidationError, SalesOrder.DoesNotExist, CargoAllocation.DoesNotExist) as exc:
            return JsonResponse({'code': 1, 'msg': str(exc)})

    @transaction.atomic
    def create_delivery_note(self, request):
        try:
            data = get_request_data(request)
            items = [
                (CargoAllocation.objects.select_for_update().get(pk=row['allocation_id']), row['quantity'])
                for row in data.pop('items', [])
            ]
            note = create_delivery_note(
                SalesOrder.objects.select_for_update().get(pk=data.pop('sales_order_id')),
                data.pop('code'), items, **data,
            )
            return JsonResponse({'code': 0, 'msg': '送货单已创建', 'data': {'id': note.id, 'total_amount': str(note.total_amount)}})
        except (KeyError, TypeError, ValueError, ValidationError, SalesOrder.DoesNotExist, CargoAllocation.DoesNotExist) as exc:
            return JsonResponse({'code': 1, 'msg': str(exc)})

    @transaction.atomic
    def create_transport_fee(self, request):
        try:
            data = get_request_data(request)
            try:
                fee_amount = Decimal(str(data['amount']))
            except (KeyError, InvalidOperation, TypeError, ValueError):
                raise ValidationError('运输费用必须是有效数字')
            if not fee_amount.is_finite():
                raise ValidationError('运输费用必须是有效数字')
            fee = TransportFee.objects.create(
                code=data['code'], amount=fee_amount, currency=data.get('currency', 'CNY'),
                route=data.get('route', ''), source_reference=data.get('source_reference', ''),
                remark=data.get('remark', ''),
                shipment_id=data.get('shipment_id') or None,
            )
            note_ids = [int(note_id) for note_id in data.get('delivery_note_ids', [])]
            if not note_ids or len(note_ids) != len(set(note_ids)):
                raise ValidationError('送货单不能为空且不能重复')
            notes = list(DeliveryNote.objects.select_for_update().filter(pk__in=note_ids))
            if len(notes) != len(note_ids):
                raise ValidationError('送货单包含重复或不存在的记录')
            allocations = allocate_transport_fee(fee, notes, data.get('manual_amounts'))
            return JsonResponse({
                'code': 0, 'msg': '运输费已按重量分摊',
                'data': {'id': fee.id, 'allocations': [
                    {'delivery_note_id': row.delivery_note_id, 'amount': str(row.amount), 'ratio': str(row.ratio)}
                    for row in allocations
                ]},
            })
        except (KeyError, TypeError, ValueError, ValidationError) as exc:
            return JsonResponse({'code': 1, 'msg': str(exc)})

    @transaction.atomic
    def create_logistics_charge(self, request):
        try:
            data = get_request_data(request)
            customer = Customer.objects.filter(pk=data.get('customer_id')).first() if data.get('customer_id') else None
            sales_order = SalesOrder.objects.filter(pk=data.get('sales_order_id')).first() if data.get('sales_order_id') else None
            delivery_note = DeliveryNote.objects.filter(pk=data.get('delivery_note_id')).first() if data.get('delivery_note_id') else None
            if data.get('customer_id') and customer is None:
                raise ValidationError('关联客户不存在')
            if data.get('sales_order_id') and sales_order is None:
                raise ValidationError('关联销售订单不存在')
            if data.get('delivery_note_id') and delivery_note is None:
                raise ValidationError('关联送货单不存在')
            bill = create_logistics_charge_bill(
                warehouse=Warehouse.objects.get(pk=data['warehouse_id']),
                fee_type=data['fee_type'],
                period_start=parse_date(data['period_start']),
                period_end=parse_date(data['period_end']),
                quantity=data.get('quantity', 0),
                customer=customer,
                sales_order=sales_order,
                delivery_note=delivery_note,
                created_by=get_request_admin(request),
            )
            return JsonResponse({'code': 0, 'msg': '物流费用账单已生成', 'data': {'id': bill.id, 'amount': str(bill.amount)}})
        except (KeyError, TypeError, ValueError, ValidationError, Warehouse.DoesNotExist) as exc:
            return JsonResponse({'code': 1, 'msg': str(exc)})

    @transaction.atomic
    def create_framework_settlement(self, request):
        try:
            data = get_request_data(request)
            settlement = create_framework_settlement(
                purchase_order=PurchaseOrder.objects.select_for_update().get(pk=data['purchase_order_id']),
                settlement_date=parse_date(data['settlement_date']),
                actual_quantity=data['actual_quantity'], payment_amount=data['payment_amount'],
                market_unit_price=data['market_unit_price'], created_by=get_request_admin(request),
            )
            return JsonResponse({'code': 0, 'msg': '框架采购结算已提交审批', 'data': {'id': settlement.id, 'derived_unit_price': str(settlement.derived_unit_price), 'difference_amount': str(settlement.difference_amount)}})
        except (KeyError, TypeError, ValueError, ValidationError, PurchaseOrder.DoesNotExist) as exc:
            return JsonResponse({'code': 1, 'msg': str(exc)})

    @transaction.atomic
    def approve_framework_settlement(self, request, pk):
        try:
            settlement = approve_framework_settlement(
                FrameworkSettlement.objects.select_for_update().get(pk=pk), get_request_admin(request))
            return JsonResponse({'code': 0, 'msg': '框架采购结算已审批并反哺成本', 'data': {'id': settlement.id}})
        except (FrameworkSettlement.DoesNotExist, ValidationError) as exc:
            return JsonResponse({'code': 1, 'msg': str(exc)})

    @transaction.atomic
    def create_repurchase(self, request):
        try:
            data = get_request_data(request)
            sales_order = SalesOrder.objects.select_for_update().get(pk=data['sales_order_id'])
            repurchase = create_repurchase(
                sales_order=sales_order,
                item=InventoryItem.objects.get(pk=data['item_id']),
                quantity=data['quantity'], repurchase_unit_price=data['repurchase_unit_price'],
                created_by=get_request_admin(request), remark=data.get('remark', ''),
            )
            return JsonResponse({'code': 0, 'msg': '回购事项已登记并记入客户余额', 'data': {'id': repurchase.id, 'difference_amount': str(repurchase.difference_amount)}})
        except (KeyError, TypeError, ValueError, ValidationError, SalesOrder.DoesNotExist, InventoryItem.DoesNotExist) as exc:
            return JsonResponse({'code': 1, 'msg': str(exc)})

    @transaction.atomic
    def release_deposit(self, request, pk):
        try:
            deposit, released = release_contract_deposit(
                ContractDeposit.objects.select_for_update().get(pk=pk), get_request_data(request).get('execution_ratio'))
            return JsonResponse({'code': 0, 'msg': '保证金退还额度已计算', 'data': {'id': deposit.id, 'released_amount': str(released), 'total_released': str(deposit.released_amount)}})
        except (KeyError, TypeError, ValueError, ValidationError, ContractDeposit.DoesNotExist) as exc:
            return JsonResponse({'code': 1, 'msg': str(exc)})

    @transaction.atomic
    def create_quality_claim(self, request):
        try:
            data = get_request_data(request)
            claim = QualityClaim.objects.create(
                code=data.get('code') or generate_code('CLM'),
                purchase_order_id=data.get('purchase_order_id') or None,
                sales_order_id=data.get('sales_order_id') or None,
                item_id=data['item_id'], claim_type=data['claim_type'],
                quantity=Decimal(str(data.get('quantity') or 0)), amount=Decimal(str(data.get('amount') or 0)),
                description=data['description'], handler=get_request_admin(request),
            )
            return JsonResponse({'code': 0, 'msg': '异常索赔已登记', 'data': {'id': claim.id}})
        except (KeyError, TypeError, ValueError, ValidationError) as exc:
            return JsonResponse({'code': 1, 'msg': str(exc)})

    @transaction.atomic
    def settle_quality_claim(self, request, pk):
        try:
            claim = settle_quality_claim(QualityClaim.objects.select_for_update().get(pk=pk), get_request_admin(request))
            return JsonResponse({'code': 0, 'msg': '异常索赔已结算', 'data': {'id': claim.id}})
        except (QualityClaim.DoesNotExist, ValidationError) as exc:
            return JsonResponse({'code': 1, 'msg': str(exc)})

    @transaction.atomic
    def create_cargo_loan(self, request):
        try:
            data = get_request_data(request)
            loan = CargoLoan.objects.create(
                code=data.get('code') or generate_code('LOAN'), item_id=data['item_id'],
                sales_order_id=data.get('sales_order_id') or None, borrower=data['borrower'],
                quantity=Decimal(str(data['quantity'])), due_date=parse_date(data['due_date']),
                remark=data.get('remark', ''),
            )
            return JsonResponse({'code': 0, 'msg': '借货记录已登记', 'data': {'id': loan.id}})
        except (KeyError, TypeError, ValueError, ValidationError) as exc:
            return JsonResponse({'code': 1, 'msg': str(exc)})

    @transaction.atomic
    def return_cargo_loan(self, request, pk):
        try:
            loan = register_cargo_loan_return(CargoLoan.objects.select_for_update().get(pk=pk), get_request_data(request).get('returned_quantity'))
            return JsonResponse({'code': 0, 'msg': '借货归还已登记', 'data': {'id': loan.id, 'returned_quantity': str(loan.returned_quantity), 'status': loan.status}})
        except (KeyError, TypeError, ValueError, ValidationError, CargoLoan.DoesNotExist) as exc:
            return JsonResponse({'code': 1, 'msg': str(exc)})


@login_required
def logistics_charge_list(request):
    return render(request, 'inventory/logistics_charge_list.html')


def purchase_order_list(request):
    return render(request, 'inventory/purchase_order_list.html')


def purchase_order_form(request):
    return render(request, 'inventory/purchase_order_form.html')


def sales_order_list(request):
    return render(request, 'inventory/sales_order_list.html')


def sales_order_form(request):
    return render(request, 'inventory/sales_order_form.html')
