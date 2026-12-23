from decimal import Decimal, InvalidOperation
import json
import logging

from django.shortcuts import render, get_object_or_404
from django.http import JsonResponse
from django.db import transaction, IntegrityError
from django.db.models import Sum
from django.utils import timezone

from ..models import (
    Inventory, StockTransaction, StockIn, StockInItem, StockOut, StockOutItem,
    StockTransfer, StockTransferItem, StockCheck, StockCheckItem,
    PurchaseOrder, PurchaseOrderItem, SalesOrder, SalesOrderItem,
)
from ..forms import (
    StockInForm, StockInItemForm, StockOutForm, StockOutItemForm,
)
from django.core.exceptions import ValidationError
from ._shared import *

logger = logging.getLogger('apps.inventory.views')


class InventoryView(InventoryMixin):
    def list(self, request):
        queryset = Inventory.objects.select_related(
            'item__category', 'warehouse', 'location').all()

        item_code = request.GET.get('item_code')
        item_name = request.GET.get('item_name')
        warehouse_id = request.GET.get('warehouse_id')
        location_id = request.GET.get('location_id')
        category_id = request.GET.get('category_id')
        status = request.GET.get('status')

        if item_code:
            queryset = queryset.filter(item__code__icontains=item_code)
        if item_name:
            queryset = queryset.filter(item__name__icontains=item_name)
        if warehouse_id:
            queryset = queryset.filter(warehouse_id=warehouse_id)
        if location_id:
            queryset = queryset.filter(location_id=location_id)
        if category_id:
            queryset = queryset.filter(item__category_id=category_id)
        if status:
            queryset = queryset.filter(status=status)

        total = queryset.aggregate(
            total_quantity=Sum('quantity'),
            total_value=Sum('total_cost')
        )
        queryset, count = self.paginate_queryset(request, queryset)

        data = [{
            'id': inv.id,
            'item_id': inv.item_id,
            'item_code': inv.item.code,
            'item_name': inv.item.name,
            'item_unit': inv.item.unit,
            'category_name': inv.item.category.name if inv.item.category else '',
            'warehouse_id': inv.warehouse_id,
            'warehouse_name': inv.warehouse.name,
            'location_id': inv.location_id,
            'location_name': inv.location.name if inv.location else '',
            'batch_number': inv.batch_number,
            'quantity': str(inv.quantity),
            'locked_quantity': str(inv.locked_quantity),
            'available_quantity': str(inv.available_quantity),
            'unit_cost': str(inv.unit_cost),
            'total_cost': str(inv.total_cost),
            'status': inv.status,
            'status_display': inv.get_status_display(),
            'expiry_date': inv.expiry_date.strftime('%Y-%m-%d') if inv.expiry_date else '',
        } for inv in queryset]

        return JsonResponse({
            'code': 0,
            'msg': 'success',
            'data': data,
            'count': count,
            'total': {
                'total_quantity': str(total['total_quantity'] or 0),
                'total_value': str(total['total_value'] or 0),
            }
        })


class StockTransactionView(InventoryMixin):
    def list(self, request):
        queryset = StockTransaction.objects.select_related(
            'item', 'warehouse', 'location', 'operator').all()

        transaction_type = request.GET.get('transaction_type')
        item_code = request.GET.get('item_code')
        start_date = request.GET.get('start_date')
        end_date = request.GET.get('end_date')

        if transaction_type:
            queryset = queryset.filter(transaction_type=transaction_type)
        if item_code:
            queryset = queryset.filter(item__code__icontains=item_code)
        if start_date:
            queryset = queryset.filter(create_time__gte=start_date)
        if end_date:
            queryset = queryset.filter(create_time__lte=end_date)

        queryset, count = self.paginate_queryset(request, queryset)

        data = [{
            'id': t.id,
            'transaction_type': t.transaction_type,
            'transaction_type_display': t.get_transaction_type_display(),
            'transaction_code': t.transaction_code,
            'item_code': t.item.code,
            'item_name': t.item.name,
            'warehouse_name': t.warehouse.name,
            'location_name': t.location.name if t.location else '',
            'batch_number': t.batch_number,
            'quantity': str(t.quantity),
            'unit_cost': str(t.unit_cost),
            'before_quantity': str(t.before_quantity),
            'after_quantity': str(t.after_quantity),
            'reference_type': t.reference_type,
            'reference_code': t.reference_code,
            'operator_name': t.operator.name if t.operator else '',
            'create_time': t.create_time.strftime('%Y-%m-%d %H:%M:%S'),
        } for t in queryset]

        return JsonResponse({'code': 0, 'msg': 'success',
                            'data': data, 'count': count})


class StockInView(InventoryMixin):
    def list(self, request):
        queryset = StockIn.objects.select_related(
            'warehouse', 'supplier', 'checker', 'stocker').all()

        status = request.GET.get('status')
        stock_in_type = request.GET.get('stock_in_type')

        if status:
            queryset = queryset.filter(status=status)
        if stock_in_type:
            queryset = queryset.filter(stock_in_type=stock_in_type)

        queryset, count = self.paginate_queryset(request, queryset)

        data = [{
            'id': si.id,
            'code': si.code,
            'stock_in_type': si.stock_in_type,
            'stock_in_type_display': si.get_stock_in_type_display(),
            'warehouse_id': si.warehouse_id,
            'warehouse_name': si.warehouse.name,
            'supplier_id': si.supplier_id,
            'supplier_name': si.supplier.name if si.supplier else '',
            'total_amount': str(si.total_amount),
            'total_quantity': str(si.total_quantity),
            'status': si.status,
            'status_display': si.get_status_display(),
            'checker_name': si.checker.name if si.checker else '',
            'check_time': si.check_time.strftime('%Y-%m-%d %H:%M:%S') if si.check_time else '',
            'stocker_name': si.stocker.name if si.stocker else '',
            'stock_time': si.stock_time.strftime('%Y-%m-%d %H:%M:%S') if si.stock_time else '',
            'create_time': si.create_time.strftime('%Y-%m-%d %H:%M:%S'),
        } for si in queryset]

        return JsonResponse({'code': 0, 'msg': 'success',
                            'data': data, 'count': count})

    def get(self, request, pk=None):
        if pk:
            stock_in = get_object_or_404(StockIn, pk=pk)
            items = StockInItem.objects.filter(
                stock_in=pk).select_related(
                'item', 'location')
            data = {
                'id': stock_in.id,
                'code': stock_in.code,
                'stock_in_type': stock_in.stock_in_type,
                'warehouse_id': stock_in.warehouse_id,
                'supplier_id': stock_in.supplier_id,
                'purchase_order_id': stock_in.purchase_order_id,
                'total_amount': str(stock_in.total_amount),
                'total_quantity': str(stock_in.total_quantity),
                'status': stock_in.status,
                'remark': stock_in.remark,
                'items': [{
                    'id': item.id,
                    'item_id': item.item_id,
                    'item_code': item.item.code,
                    'item_name': item.item.name,
                    'location_id': item.location_id,
                    'location_name': item.location.name if item.location else '',
                    'batch_number': item.batch_number,
                    'quantity': str(item.quantity),
                    'unit_cost': str(item.unit_cost),
                    'amount': str(item.amount),
                } for item in items]
            }
            return JsonResponse({'code': 0, 'msg': 'success', 'data': data})
        else:
            return self.list(request)

    @transaction.atomic
    def create(self, request):
        try:
            data = json.loads(request.body)
            if data.get('stock_in_type') == 'production':
                raise ValueError('生产入库单由生产管理中的成品入库过账生成')
            items_data = data.pop('items', [])
            if not isinstance(items_data, list) or not items_data:
                raise ValueError('入库明细不能为空')
            data.update(status=1, total_amount=0, total_quantity=0)
            data['code'] = data.get('code') or generate_code('IN')
            form = StockInForm(data)
            if form.is_valid():
                stock_in = form.save(commit=False)
                if not data.get('code'):
                    stock_in.code = generate_code('IN')
                stock_in.save()

                total_amount = Decimal('0')
                total_quantity = Decimal('0')

                for item_data in items_data:
                    item_data['stock_in'] = stock_in.id
                    item_data['amount'] = 0
                    item_form = StockInItemForm(item_data)
                    if not item_form.is_valid():
                        raise ValueError(str(item_form.errors))
                    item = item_form.save(commit=False)
                    if item.quantity <= 0 or item.unit_cost < 0:
                        raise ValueError('入库数量必须大于零，单位成本不能为负数')
                    if item.location_id and item.location.warehouse_id != stock_in.warehouse_id:
                        raise ValueError('入库库位不属于所选仓库')
                    item.amount = (item.quantity * item.unit_cost).quantize(Decimal('0.01'))
                    item.save()
                    total_amount += item.amount
                    total_quantity += item.quantity

                stock_in.total_amount = total_amount
                stock_in.total_quantity = total_quantity
                stock_in.save()

                return JsonResponse(
                    {'code': 0, 'msg': '创建成功', 'data': {'id': stock_in.id}})
            return JsonResponse({'code': 1, 'msg': form.errors})
        except Exception as e:
            transaction.set_rollback(True)
            logger.error(f"创建入库单失败: {e}")
            return JsonResponse({'code': 1, 'msg': str(e)})

    @transaction.atomic
    def check(self, request, pk):
        try:
            stock_in = get_object_or_404(StockIn, pk=pk)
            if stock_in.status != 1:
                return JsonResponse({'code': 1, 'msg': '只有待审核状态才能审核'})

            stock_in.status = 2
            stock_in.checker = get_request_admin(request)
            stock_in.check_time = timezone.now()
            stock_in.save()

            return JsonResponse({'code': 0, 'msg': '审核成功'})
        except Exception as e:
            logger.error(f"审核入库单失败: {e}")
            return JsonResponse({'code': 1, 'msg': str(e)})

    @transaction.atomic
    def stock_in(self, request, pk):
        try:
            stock_in = get_object_or_404(StockIn.objects.select_for_update(), pk=pk)
            if stock_in.status != 2:
                return JsonResponse({'code': 1, 'msg': '只有已审核状态才能入库'})

            admin = get_request_admin(request)
            items = list(StockInItem.objects.filter(stock_in=stock_in).select_for_update().select_related(
                'item', 'location', 'purchase_order_item', 'return_stock_out_item'))
            purchase_lines = {}
            returned_sales_lines = {}
            for item in items:
                if item.purchase_order_item_id:
                    order_item = PurchaseOrderItem.objects.select_for_update().get(pk=item.purchase_order_item_id)
                    if stock_in.purchase_order_id and order_item.purchase_order_id != stock_in.purchase_order_id:
                        raise ValueError('入库明细与采购订单不匹配')
                    if order_item.received_quantity + item.quantity > order_item.quantity:
                        raise ValueError(f'采购订单物料 {item.item.code} 的收货数量超过订单数量')
                    purchase_lines[order_item.id] = order_item
                if item.return_stock_out_item_id:
                    source_item = StockOutItem.objects.select_for_update().get(
                        pk=item.return_stock_out_item_id)
                    if stock_in.return_stock_out_id and source_item.stock_out_id != stock_in.return_stock_out_id:
                        raise ValueError('销售退货明细与来源出库单不匹配')
                    if source_item.item_id != item.item_id or source_item.batch_number != item.batch_number:
                        raise ValueError('销售退货必须回到原出库物料和批次')
                    returned_quantity = StockInItem.objects.filter(
                        return_stock_out_item=source_item,
                        stock_in__status__in=[2, 3],
                    ).exclude(pk=item.pk).aggregate(total=Sum('quantity'))['total'] or Decimal('0')
                    if returned_quantity + item.quantity > source_item.quantity:
                        raise ValueError(f'物料 {item.item.code} 的退货数量超过原出库数量')
                    if source_item.sales_order_item_id:
                        returned_sales_lines[source_item.sales_order_item_id] = source_item.sales_order_item_id

            for item in items:
                inventory, _ = Inventory.objects.select_for_update().get_or_create(
                    item=item.item,
                    warehouse=stock_in.warehouse,
                    location=item.location,
                    batch_number=item.batch_number or '',
                    defaults={'quantity': 0, 'unit_cost': item.unit_cost},
                )
                before_quantity = inventory.quantity
                inventory.quantity += item.quantity
                inventory.unit_cost = item.unit_cost
                inventory.last_movement_date = timezone.now()
                inventory.save()
                StockTransaction.objects.create(
                    transaction_type='stock_in', transaction_code=stock_in.code,
                    item=item.item, warehouse=stock_in.warehouse, location=item.location,
                    batch_number=item.batch_number, quantity=item.quantity,
                    unit_cost=item.unit_cost, total_cost=item.amount,
                    before_quantity=before_quantity, after_quantity=inventory.quantity,
                    reference_type='StockIn', reference_id=stock_in.id,
                    reference_code=stock_in.code, operator=admin,
                )
                if item.purchase_order_item_id:
                    order_item = purchase_lines[item.purchase_order_item_id]
                    order_item.received_quantity += item.quantity
                    order_item.actual_date = timezone.now().date()
                    order_item.save(update_fields=['received_quantity', 'actual_date'])
                if item.return_stock_out_item_id:
                    source_item = StockOutItem.objects.select_for_update().select_related(
                        'sales_order_item').get(pk=item.return_stock_out_item_id)
                    if source_item.sales_order_item_id:
                        order_item = SalesOrderItem.objects.select_for_update().get(
                            pk=source_item.sales_order_item_id)
                        order_item.shipped_quantity -= item.quantity
                        order_item.cost_amount = max(
                            Decimal('0'), order_item.cost_amount - item.quantity * source_item.unit_cost)
                        order_item.actual_date = timezone.now().date()
                        order_item.save(update_fields=[
                            'shipped_quantity', 'cost_amount', 'actual_date'])

            for order_id in {line.purchase_order_id for line in purchase_lines.values()}:
                order = PurchaseOrder.objects.select_for_update().get(pk=order_id)
                update_purchase_order_receipt_totals(order)

            for order_item_id in returned_sales_lines:
                sales_order_id = SalesOrderItem.objects.only('sales_order_id').get(
                    pk=order_item_id).sales_order_id
                order = SalesOrder.objects.select_for_update().get(pk=sales_order_id)
                update_sales_order_shipment_totals(order)

            stock_in.status = 3
            stock_in.stocker = admin
            stock_in.stock_time = timezone.now()
            stock_in.save(update_fields=['status', 'stocker', 'stock_time'])
            if stock_in.stock_in_type == 'purchase':
                create_inventory_voucher(
                    'inventory_purchase_receipt', stock_in.id, stock_in.code,
                    f'采购收货入库 {stock_in.code}', stock_in.total_amount,
                    'inventory_account', 'purchase_clearing_account')
            elif stock_in.return_stock_out_id:
                create_inventory_voucher(
                    'inventory_sales_return', stock_in.id, stock_in.code,
                    f'销售退货入库 {stock_in.code}', stock_in.total_amount,
                    'inventory_account', 'cost_of_sales_account')

            return JsonResponse({'code': 0, 'msg': '入库成功'})
        except Exception as e:
            transaction.set_rollback(True)
            logger.error(f"入库操作失败: {e}")
            return JsonResponse({'code': 1, 'msg': str(e)})

    @transaction.atomic
    def cancel(self, request, pk):
        stock_in = get_object_or_404(StockIn.objects.select_for_update(), pk=pk)
        if stock_in.status not in [1, 2]:
            return JsonResponse({'code': 1, 'msg': '只有待审核或已审核入库单可以取消'})
        stock_in.status = 4
        stock_in.remark = (stock_in.remark + '\n已取消').strip()
        stock_in.save(update_fields=['status', 'remark'])
        return JsonResponse({'code': 0, 'msg': '入库单已取消'})


class StockOutView(InventoryMixin):
    def list(self, request):
        queryset = StockOut.objects.select_related(
            'warehouse', 'customer', 'checker', 'stocker').all()

        status = request.GET.get('status')
        stock_out_type = request.GET.get('stock_out_type')

        if status:
            queryset = queryset.filter(status=status)
        if stock_out_type:
            queryset = queryset.filter(stock_out_type=stock_out_type)

        queryset, count = self.paginate_queryset(request, queryset)

        data = [{
            'id': so.id,
            'code': so.code,
            'stock_out_type': so.stock_out_type,
            'stock_out_type_display': so.get_stock_out_type_display(),
            'warehouse_id': so.warehouse_id,
            'warehouse_name': so.warehouse.name,
            'customer_id': so.customer_id,
            'customer_name': so.customer.name if so.customer else '',
            'total_amount': str(so.total_amount),
            'total_quantity': str(so.total_quantity),
            'status': so.status,
            'status_display': so.get_status_display(),
            'checker_name': so.checker.name if so.checker else '',
            'check_time': so.check_time.strftime('%Y-%m-%d %H:%M:%S') if so.check_time else '',
            'stocker_name': so.stocker.name if so.stocker else '',
            'stock_time': so.stock_time.strftime('%Y-%m-%d %H:%M:%S') if so.stock_time else '',
            'create_time': so.create_time.strftime('%Y-%m-%d %H:%M:%S'),
        } for so in queryset]

        return JsonResponse({'code': 0, 'msg': 'success',
                            'data': data, 'count': count})

    def get(self, request, pk=None):
        if pk:
            stock_out = get_object_or_404(StockOut, pk=pk)
            items = StockOutItem.objects.filter(
                stock_out=pk).select_related(
                'item', 'location')
            data = {
                'id': stock_out.id,
                'code': stock_out.code,
                'stock_out_type': stock_out.stock_out_type,
                'warehouse_id': stock_out.warehouse_id,
                'customer_id': stock_out.customer_id,
                'sales_order_id': stock_out.sales_order_id,
                'total_amount': str(stock_out.total_amount),
                'total_quantity': str(stock_out.total_quantity),
                'status': stock_out.status,
                'remark': stock_out.remark,
                'items': [{
                    'id': item.id,
                    'item_id': item.item_id,
                    'item_code': item.item.code,
                    'item_name': item.item.name,
                    'location_id': item.location_id,
                    'location_name': item.location.name if item.location else '',
                    'batch_number': item.batch_number,
                    'quantity': str(item.quantity),
                    'unit_cost': str(item.unit_cost),
                    'amount': str(item.amount),
                } for item in items]
            }
            return JsonResponse({'code': 0, 'msg': 'success', 'data': data})
        else:
            return self.list(request)

    @transaction.atomic
    def create(self, request):
        try:
            data = json.loads(request.body)
            if data.get('stock_out_type') == 'production':
                raise ValueError('生产领料出库单由生产管理中的领料单过账生成')
            items_data = data.pop('items', [])
            if not isinstance(items_data, list) or not items_data:
                raise ValueError('出库明细不能为空')
            data.update(status=1, total_amount=0, total_quantity=0)
            data['code'] = data.get('code') or generate_code('OUT')
            form = StockOutForm(data)
            if form.is_valid():
                stock_out = form.save(commit=False)
                if not data.get('code'):
                    stock_out.code = generate_code('OUT')
                stock_out.save()

                total_amount = Decimal('0')
                total_quantity = Decimal('0')

                for item_data in items_data:
                    item_data['stock_out'] = stock_out.id
                    item_data['amount'] = 0
                    item_form = StockOutItemForm(item_data)
                    if not item_form.is_valid():
                        raise ValueError(str(item_form.errors))
                    item = item_form.save(commit=False)
                    if item.quantity <= 0 or item.unit_cost < 0:
                        raise ValueError('出库数量必须大于零，单位成本不能为负数')
                    if item.location_id and item.location.warehouse_id != stock_out.warehouse_id:
                        raise ValueError('出库库位不属于所选仓库')
                    item.amount = (item.quantity * item.unit_cost).quantize(Decimal('0.01'))
                    item.save()
                    total_amount += item.amount
                    total_quantity += item.quantity

                stock_out.total_amount = total_amount
                stock_out.total_quantity = total_quantity
                stock_out.save()

                return JsonResponse(
                    {'code': 0, 'msg': '创建成功', 'data': {'id': stock_out.id}})
            return JsonResponse({'code': 1, 'msg': form.errors})
        except Exception as e:
            transaction.set_rollback(True)
            logger.error(f"创建出库单失败: {e}")
            return JsonResponse({'code': 1, 'msg': str(e)})

    @transaction.atomic
    def check(self, request, pk):
        try:
            stock_out = get_object_or_404(StockOut, pk=pk)
            if stock_out.status != 1:
                return JsonResponse({'code': 1, 'msg': '只有待审核状态才能审核'})

            stock_out.status = 2
            stock_out.checker = get_request_admin(request)
            stock_out.check_time = timezone.now()
            stock_out.save()

            return JsonResponse({'code': 0, 'msg': '审核成功'})
        except Exception as e:
            logger.error(f"审核出库单失败: {e}")
            return JsonResponse({'code': 1, 'msg': str(e)})

    @transaction.atomic
    def stock_out(self, request, pk):
        try:
            stock_out = get_object_or_404(StockOut.objects.select_for_update(), pk=pk)
            if stock_out.status != 2:
                return JsonResponse({'code': 1, 'msg': '只有已审核状态才能出库'})

            admin = get_request_admin(request)
            items = list(StockOutItem.objects.filter(stock_out=stock_out).select_for_update().select_related(
                'item', 'location', 'sales_order_item', 'return_stock_in_item'))
            sales_lines = {}
            returned_purchase_lines = {}
            for item in items:
                if stock_out.stock_out_type == 'sale' and not item.batch_number:
                    raise ValueError(f'销售出库物料 {item.item.code} 必须指定批次')
                if item.sales_order_item_id:
                    order_item = SalesOrderItem.objects.select_for_update().get(pk=item.sales_order_item_id)
                    if stock_out.sales_order_id and order_item.sales_order_id != stock_out.sales_order_id:
                        raise ValueError('出库明细与销售订单不匹配')
                    if order_item.batch_number != item.batch_number:
                        raise ValueError(f'销售订单物料 {item.item.code} 的出库批次不一致')
                    if order_item.shipped_quantity + item.quantity > order_item.quantity:
                        raise ValueError(f'销售订单物料 {item.item.code} 的发货数量超过订单数量')
                    sales_lines[order_item.id] = order_item
                if item.return_stock_in_item_id:
                    source_item = StockInItem.objects.select_for_update().get(
                        pk=item.return_stock_in_item_id)
                    if stock_out.return_stock_in_id and source_item.stock_in_id != stock_out.return_stock_in_id:
                        raise ValueError('采购退货明细与来源入库单不匹配')
                    if source_item.item_id != item.item_id or source_item.batch_number != item.batch_number:
                        raise ValueError('采购退货必须使用原入库物料和批次')
                    returned_quantity = StockOutItem.objects.filter(
                        return_stock_in_item=source_item,
                        stock_out__status__in=[2, 3],
                    ).exclude(pk=item.pk).aggregate(total=Sum('quantity'))['total'] or Decimal('0')
                    if returned_quantity + item.quantity > source_item.quantity:
                        raise ValueError(f'物料 {item.item.code} 的退货数量超过原入库数量')
                    if source_item.purchase_order_item_id:
                        returned_purchase_lines[source_item.purchase_order_item_id] = source_item.purchase_order_item_id

            total_cost = Decimal('0')
            for item in items:
                inventory = Inventory.objects.select_for_update().get(
                    item=item.item,
                    warehouse=stock_out.warehouse,
                    location=item.location,
                    batch_number=item.batch_number or '',
                )
                if item.sales_order_item_id:
                    if inventory.quantity < item.quantity or inventory.locked_quantity < item.quantity:
                        raise ValueError(f'物料 {item.item.code} 的指定批次预占库存不足')
                elif inventory.available_quantity < item.quantity:
                    raise ValueError(f'物料 {item.item.code} 的指定批次库存不足')
                before_quantity = inventory.quantity
                inventory.quantity -= item.quantity
                if item.sales_order_item_id:
                    inventory.locked_quantity -= item.quantity
                inventory.last_movement_date = timezone.now()
                inventory.save()
                item.unit_cost = inventory.unit_cost
                item.amount = item.quantity * inventory.unit_cost
                item.save(update_fields=['unit_cost', 'amount'])
                total_cost += item.amount
                StockTransaction.objects.create(
                    transaction_type='stock_out', transaction_code=stock_out.code,
                    item=item.item, warehouse=stock_out.warehouse, location=item.location,
                    batch_number=item.batch_number, quantity=-item.quantity,
                    unit_cost=inventory.unit_cost, total_cost=-item.amount,
                    before_quantity=before_quantity, after_quantity=inventory.quantity,
                    reference_type='StockOut', reference_id=stock_out.id,
                    reference_code=stock_out.code, operator=admin,
                )
                if item.sales_order_item_id:
                    order_item = sales_lines[item.sales_order_item_id]
                    order_item.shipped_quantity += item.quantity
                    order_item.unit_cost = inventory.unit_cost
                    order_item.cost_amount += item.amount
                    order_item.actual_date = timezone.now().date()
                    order_item.save(update_fields=['shipped_quantity', 'unit_cost', 'cost_amount', 'actual_date'])
                if item.return_stock_in_item_id:
                    source_item = StockInItem.objects.select_for_update().select_related(
                        'purchase_order_item').get(pk=item.return_stock_in_item_id)
                    if source_item.purchase_order_item_id:
                        order_item = PurchaseOrderItem.objects.select_for_update().get(
                            pk=source_item.purchase_order_item_id)
                        order_item.received_quantity -= item.quantity
                        order_item.actual_date = timezone.now().date()
                        order_item.save(update_fields=['received_quantity', 'actual_date'])

            for order_id in {line.sales_order_id for line in sales_lines.values()}:
                order = SalesOrder.objects.select_for_update().get(pk=order_id)
                update_sales_order_shipment_totals(order)

            for order_item_id in returned_purchase_lines:
                purchase_order_id = PurchaseOrderItem.objects.only('purchase_order_id').get(
                    pk=order_item_id).purchase_order_id
                order = PurchaseOrder.objects.select_for_update().get(pk=purchase_order_id)
                update_purchase_order_receipt_totals(order)

            stock_out.status = 3
            stock_out.total_amount = total_cost
            stock_out.stocker = admin
            stock_out.stock_time = timezone.now()
            stock_out.save(update_fields=['status', 'total_amount', 'stocker', 'stock_time'])
            if stock_out.stock_out_type == 'sale':
                create_inventory_voucher(
                    'inventory_sales_shipment', stock_out.id, stock_out.code,
                    f'销售发货出库 {stock_out.code}', total_cost,
                    'cost_of_sales_account', 'inventory_account')
            elif stock_out.stock_out_type == 'purchase_return':
                create_inventory_voucher(
                    'inventory_purchase_return', stock_out.id, stock_out.code,
                    f'采购退货出库 {stock_out.code}', total_cost,
                    'purchase_clearing_account', 'inventory_account')

            return JsonResponse({'code': 0, 'msg': '出库成功'})
        except Inventory.DoesNotExist:
            transaction.set_rollback(True)
            return JsonResponse({'code': 1, 'msg': '指定批次的库存记录不存在'})
        except Exception as e:
            transaction.set_rollback(True)
            logger.error(f"出库操作失败: {e}")
            return JsonResponse({'code': 1, 'msg': str(e)})

    @transaction.atomic
    def cancel(self, request, pk):
        stock_out = get_object_or_404(StockOut.objects.select_for_update(), pk=pk)
        if stock_out.status not in [1, 2]:
            return JsonResponse({'code': 1, 'msg': '只有待审核或已审核出库单可以取消'})

        for item in StockOutItem.objects.select_for_update().filter(stock_out=stock_out):
            if not item.sales_order_item_id:
                continue
            inventory = Inventory.objects.select_for_update().filter(
                item=item.item,
                warehouse=stock_out.warehouse,
                location=item.location,
                batch_number=item.batch_number or '',
            ).first()
            if inventory:
                inventory.locked_quantity = max(Decimal('0'), inventory.locked_quantity - item.quantity)
                inventory.last_movement_date = timezone.now()
                inventory.save(update_fields=[
                    'locked_quantity', 'available_quantity', 'last_movement_date', 'total_cost'])

        stock_out.status = 4
        stock_out.remark = (stock_out.remark + '\n已取消并释放销售库存预占').strip()
        stock_out.save(update_fields=['status', 'remark'])
        if stock_out.sales_order_id:
            order = SalesOrder.objects.select_for_update().get(pk=stock_out.sales_order_id)
            update_sales_order_shipment_totals(order)
        return JsonResponse({'code': 0, 'msg': '取消成功，已释放库存预占'})


class StockTransferView(InventoryMixin):
    def list(self, request):
        queryset = StockTransfer.objects.select_related(
            'from_warehouse', 'to_warehouse', 'requester', 'checker', 'executor').all()

        status = request.GET.get('status')

        if status:
            queryset = queryset.filter(status=status)

        queryset, count = self.paginate_queryset(request, queryset)

        data = [{
            'id': st.id,
            'code': st.code,
            'from_warehouse_id': st.from_warehouse_id,
            'from_warehouse_name': st.from_warehouse.name,
            'to_warehouse_id': st.to_warehouse_id,
            'to_warehouse_name': st.to_warehouse.name,
            'total_quantity': str(st.total_quantity),
            'total_amount': str(st.total_amount),
            'status': st.status,
            'status_display': st.get_status_display(),
            'requester_name': st.requester.name if st.requester else '',
            'checker_name': st.checker.name if st.checker else '',
            'executor_name': st.executor.name if st.executor else '',
            'create_time': st.create_time.strftime('%Y-%m-%d %H:%M:%S'),
        } for st in queryset]

        return JsonResponse({'code': 0, 'msg': 'success',
                            'data': data, 'count': count})

    def get(self, request, pk):
        transfer = get_object_or_404(
            StockTransfer.objects.select_related(
                'from_warehouse', 'to_warehouse', 'requester'),
            pk=pk,
        )
        return JsonResponse({
            'code': 0,
            'msg': 'success',
            'data': {
                'id': transfer.id,
                'code': transfer.code,
                'from_warehouse_id': transfer.from_warehouse_id,
                'to_warehouse_id': transfer.to_warehouse_id,
                'requester_id': transfer.requester_id,
                'total_quantity': str(transfer.total_quantity),
                'total_amount': str(transfer.total_amount),
                'status': transfer.status,
                'remark': transfer.remark,
                'items': [{
                    'id': item.id,
                    'item_id': item.item_id,
                    'item_code': item.item.code,
                    'item_name': item.item.name,
                    'from_location_id': item.from_location_id,
                    'to_location_id': item.to_location_id,
                    'batch_number': item.batch_number,
                    'quantity': str(item.quantity),
                    'unit_cost': str(item.unit_cost),
                    'amount': str(item.amount),
                } for item in transfer.items.select_related('item')],
            },
        })

    @transaction.atomic
    def create(self, request):
        try:
            data = json.loads(request.body or '{}')
            items_data = data.pop('items', [])
            if not items_data:
                return JsonResponse({'code': 1, 'msg': '调拨单至少需要一条明细'})
            from_warehouse_id = data.get('from_warehouse_id')
            to_warehouse_id = data.get('to_warehouse_id')
            if not from_warehouse_id or not to_warehouse_id:
                return JsonResponse({'code': 1, 'msg': '请选择调出和调入仓库'})
            if str(from_warehouse_id) == str(to_warehouse_id):
                return JsonResponse({'code': 1, 'msg': '调出仓库和调入仓库不能相同'})

            requester = getattr(request, 'user', None)
            if not getattr(requester, 'is_authenticated', False):
                requester = None
            transfer = StockTransfer.objects.create(
                code=data.get('code') or generate_code('TR'),
                from_warehouse_id=from_warehouse_id,
                to_warehouse_id=to_warehouse_id,
                requester=requester,
                remark=data.get('remark', ''),
            )
            total_quantity = Decimal('0')
            total_amount = Decimal('0')
            for item_data in items_data:
                quantity = Decimal(str(item_data.get('quantity') or '0'))
                if not quantity.is_finite() or quantity <= 0:
                    raise ValueError('调拨数量必须大于 0')
                unit_cost = Decimal(str(item_data.get('unit_cost') or '0'))
                if not unit_cost.is_finite() or unit_cost < 0:
                    raise ValueError('调拨成本必须是非负数字')
                amount = quantity * unit_cost
                StockTransferItem.objects.create(
                    stock_transfer=transfer,
                    item_id=item_data['item_id'],
                    from_location_id=item_data.get('from_location_id') or None,
                    to_location_id=item_data.get('to_location_id') or None,
                    batch_number=item_data.get('batch_number', ''),
                    quantity=quantity,
                    unit_cost=unit_cost,
                    amount=amount,
                    remark=item_data.get('remark', ''),
                )
                total_quantity += quantity
                total_amount += amount
            transfer.total_quantity = total_quantity
            transfer.total_amount = total_amount
            transfer.save(update_fields=['total_quantity', 'total_amount'])
            return JsonResponse({'code': 0, 'msg': '创建成功', 'data': {'id': transfer.id}})
        except (KeyError, ValueError, TypeError, InvalidOperation, ValidationError, IntegrityError) as exc:
            transaction.set_rollback(True)
            return JsonResponse({'code': 1, 'msg': str(exc)})

    @transaction.atomic
    def check(self, request, pk):
        transfer = get_object_or_404(StockTransfer.objects.select_for_update(), pk=pk)
        if transfer.status != 1:
            return JsonResponse({'code': 1, 'msg': '只有待审核调拨单可以审核'})
        transfer.status = 2
        transfer.checker = request.user if request.user.is_authenticated else None
        transfer.check_time = timezone.now()
        transfer.save(update_fields=['status', 'checker', 'check_time'])
        return JsonResponse({'code': 0, 'msg': '审核成功'})

    @transaction.atomic
    def execute(self, request, pk):
        transfer = get_object_or_404(StockTransfer.objects.select_for_update(), pk=pk)
        if transfer.status != 2:
            return JsonResponse({'code': 1, 'msg': '只有已审核调拨单可以执行'})
        operator = request.user if request.user.is_authenticated else None
        items = transfer.items.select_related('item', 'from_location', 'to_location').select_for_update()
        for item in items:
            source = Inventory.objects.select_for_update().get(
                item=item.item,
                warehouse=transfer.from_warehouse,
                location=item.from_location,
                batch_number=item.batch_number or '',
            )
            if source.available_quantity < item.quantity:
                raise ValueError(f'物料 {item.item.code} 可用库存不足')
            before_source = source.quantity
            source.quantity -= item.quantity
            source.last_movement_date = timezone.now()
            source.save()
            target, _ = Inventory.objects.select_for_update().get_or_create(
                item=item.item,
                warehouse=transfer.to_warehouse,
                location=item.to_location,
                batch_number=item.batch_number or '',
                defaults={'quantity': 0, 'unit_cost': item.unit_cost},
            )
            before_target = target.quantity
            target.quantity += item.quantity
            target.unit_cost = item.unit_cost
            target.last_movement_date = timezone.now()
            target.save()
            for warehouse, location, quantity, before, after in (
                (transfer.from_warehouse, item.from_location, -item.quantity, before_source, source.quantity),
                (transfer.to_warehouse, item.to_location, item.quantity, before_target, target.quantity),
            ):
                StockTransaction.objects.create(
                    transaction_type='transfer', transaction_code=transfer.code,
                    item=item.item, warehouse=warehouse, location=location,
                    batch_number=item.batch_number, quantity=quantity,
                    unit_cost=item.unit_cost, total_cost=quantity * item.unit_cost,
                    before_quantity=before, after_quantity=after,
                    reference_type='StockTransfer', reference_id=transfer.id,
                    reference_code=transfer.code, operator=operator,
                )
            item.transferred_quantity = item.quantity
            item.save(update_fields=['transferred_quantity'])
        transfer.status = 4
        transfer.executor = operator
        transfer.execute_time = timezone.now()
        transfer.complete_time = timezone.now()
        transfer.save(update_fields=['status', 'executor', 'execute_time', 'complete_time'])
        return JsonResponse({'code': 0, 'msg': '调拨执行成功'})

    @transaction.atomic
    def cancel(self, request, pk):
        transfer = get_object_or_404(StockTransfer.objects.select_for_update(), pk=pk)
        if transfer.status not in (1, 2):
            return JsonResponse({'code': 1, 'msg': '只有待审核或已审核调拨单可以取消'})
        transfer.status = 5
        transfer.save(update_fields=['status'])
        return JsonResponse({'code': 0, 'msg': '调拨单已取消'})


class StockCheckView(InventoryMixin):
    def list(self, request):
        queryset = StockCheck.objects.select_related(
            'warehouse', 'checker').all()

        status = request.GET.get('status')
        check_type = request.GET.get('check_type')

        if status:
            queryset = queryset.filter(status=status)
        if check_type:
            queryset = queryset.filter(check_type=check_type)

        queryset, count = self.paginate_queryset(request, queryset)

        data = [{
            'id': sc.id,
            'code': sc.code,
            'check_type': sc.check_type,
            'check_type_display': sc.get_check_type_display(),
            'warehouse_id': sc.warehouse_id,
            'warehouse_name': sc.warehouse.name,
            'total_items': sc.total_items,
            'checked_items': sc.checked_items,
            'status': sc.status,
            'status_display': sc.get_status_display(),
            'profit_amount': str(sc.profit_amount),
            'loss_amount': str(sc.loss_amount),
            'checker_name': sc.checker.name if sc.checker else '',
            'check_time': sc.check_time.strftime('%Y-%m-%d %H:%M:%S') if sc.check_time else '',
            'complete_time': sc.complete_time.strftime('%Y-%m-%d %H:%M:%S') if sc.complete_time else '',
            'create_time': sc.create_time.strftime('%Y-%m-%d %H:%M:%S'),
        } for sc in queryset]

        return JsonResponse({'code': 0, 'msg': 'success',
                            'data': data, 'count': count})

    def get(self, request, pk):
        stock_check = get_object_or_404(
            StockCheck.objects.select_related('warehouse', 'category', 'checker'), pk=pk)
        return JsonResponse({
            'code': 0,
            'msg': 'success',
            'data': {
                'id': stock_check.id,
                'code': stock_check.code,
                'check_type': stock_check.check_type,
                'warehouse_id': stock_check.warehouse_id,
                'category_id': stock_check.category_id,
                'total_items': stock_check.total_items,
                'checked_items': stock_check.checked_items,
                'status': stock_check.status,
                'remark': stock_check.remark,
                'items': [{
                    'id': item.id,
                    'item_id': item.item_id,
                    'item_code': item.item.code,
                    'item_name': item.item.name,
                    'location_id': item.location_id,
                    'location_name': item.location.name if item.location else '',
                    'batch_number': item.batch_number,
                    'system_quantity': float(item.system_quantity),
                    'actual_quantity': float(item.actual_quantity),
                    'difference': float(item.difference),
                    'unit_cost': float(item.unit_cost),
                    'difference_amount': float(item.difference_amount),
                    'status': item.status,
                } for item in stock_check.items.select_related('item', 'location')],
            },
        })

    @transaction.atomic
    def create(self, request):
        try:
            data = json.loads(request.body or '{}')
            items_data = data.get('items') or []
            if not items_data:
                raise ValueError('盘点单至少需要一条明细')
            warehouse_id = data.get('warehouse_id')
            if not warehouse_id:
                raise ValueError('请选择盘点仓库')
            stock_check = StockCheck.objects.create(
                code=data.get('code') or generate_code('CK'),
                check_type=data.get('check_type') or 'partial',
                warehouse_id=warehouse_id,
                category_id=data.get('category_id') or None,
                status=2,
                checker=get_request_admin(request),
                check_time=timezone.now(),
                remark=data.get('remark', ''),
            )
            profit_amount = Decimal('0')
            loss_amount = Decimal('0')
            for item_data in items_data:
                if not item_data.get('item_id'):
                    raise ValueError('盘点明细缺少物料')
                if item_data.get('actual_quantity') in (None, ''):
                    raise ValueError('请填写实盘数量')
                actual_quantity = Decimal(str(item_data['actual_quantity']))
                if actual_quantity < 0:
                    raise ValueError('实盘数量不能小于 0')
                location_id = item_data.get('location_id') or None
                batch_number = item_data.get('batch_number') or ''
                inventory = Inventory.objects.filter(
                    item_id=item_data['item_id'], warehouse_id=warehouse_id,
                    location_id=location_id, batch_number=batch_number,
                ).first()
                system_quantity = inventory.quantity if inventory else Decimal('0')
                item_cost = Decimal(str(item_data.get('unit_cost') or (inventory.unit_cost if inventory else '0')))
                difference = actual_quantity - system_quantity
                difference_amount = difference * item_cost
                item_status = 4 if difference > 0 else 5 if difference < 0 else 2
                StockCheckItem.objects.create(
                    stock_check=stock_check, item_id=item_data['item_id'],
                    location_id=location_id, batch_number=batch_number,
                    system_quantity=system_quantity, actual_quantity=actual_quantity,
                    difference=difference, unit_cost=item_cost,
                    difference_amount=difference_amount, status=item_status,
                    checker=get_request_admin(request), check_time=timezone.now(),
                    remark=item_data.get('remark', ''),
                )
                if difference_amount > 0:
                    profit_amount += difference_amount
                elif difference_amount < 0:
                    loss_amount += -difference_amount
            stock_check.total_items = len(items_data)
            stock_check.checked_items = len(items_data)
            stock_check.profit_amount = profit_amount
            stock_check.loss_amount = loss_amount
            stock_check.save(update_fields=['total_items', 'checked_items', 'profit_amount', 'loss_amount'])
            return JsonResponse({'code': 0, 'msg': '盘点已录入，等待提交审批', 'data': {'id': stock_check.id}})
        except Exception as exc:
            transaction.set_rollback(True)
            logger.error(f"创建盘点单失败: {exc}")
            return JsonResponse({'code': 1, 'msg': str(exc)})

    @transaction.atomic
    def submit(self, request, pk):
        stock_check = get_object_or_404(StockCheck.objects.select_for_update(), pk=pk)
        if stock_check.status != 2:
            return JsonResponse({'code': 1, 'msg': '只有盘点中的单据可以提交审批'})
        if not stock_check.total_items or stock_check.checked_items != stock_check.total_items:
            return JsonResponse({'code': 1, 'msg': '请完成全部盘点明细后再提交审批'})
        stock_check.status = 5
        stock_check.save(update_fields=['status'])
        return JsonResponse({'code': 0, 'msg': '已提交审批，库存尚未调整'})

    @transaction.atomic
    def approve(self, request, pk):
        try:
            stock_check = get_object_or_404(StockCheck.objects.select_for_update(), pk=pk)
            if stock_check.status != 5:
                return JsonResponse({'code': 1, 'msg': '只有待审批盘点单可以审批调整'})
            operator = get_request_admin(request)
            for item in stock_check.items.select_for_update().select_related('item', 'location'):
                if not item.difference:
                    continue
                inventory, _ = Inventory.objects.select_for_update().get_or_create(
                    item=item.item, warehouse=stock_check.warehouse, location=item.location,
                    batch_number=item.batch_number or '',
                    defaults={'quantity': 0, 'unit_cost': item.unit_cost},
                )
                before_quantity = inventory.quantity
                after_quantity = before_quantity + item.difference
                if after_quantity < 0:
                    raise ValueError(f'物料 {item.item.code} 审批调整后库存不能小于 0')
                inventory.quantity = after_quantity
                inventory.last_movement_date = timezone.now()
                inventory.save()
                StockTransaction.objects.create(
                    transaction_type='check', transaction_code=stock_check.code,
                    item=item.item, warehouse=stock_check.warehouse, location=item.location,
                    batch_number=item.batch_number, quantity=item.difference,
                    unit_cost=item.unit_cost, total_cost=item.difference_amount,
                    before_quantity=before_quantity, after_quantity=after_quantity,
                    reference_type='StockCheck', reference_id=stock_check.id,
                    reference_code=stock_check.code, operator=operator,
                    remark='盘点审批差异调整',
                )
            stock_check.status = 3
            stock_check.complete_time = timezone.now()
            stock_check.save(update_fields=['status', 'complete_time'])
            return JsonResponse({'code': 0, 'msg': '审批成功，库存已按盘点差异调整'})
        except Exception as exc:
            transaction.set_rollback(True)
            logger.error(f"审批盘点单失败: {exc}")
            return JsonResponse({'code': 1, 'msg': str(exc)})


def inventory_list(request):
    return render(request, 'inventory/inventory_list.html')


def transaction_list(request):
    return render(request, 'inventory/transaction_list.html')


def stock_in_list(request):
    return render(request, 'inventory/stock_in_list.html')


def stock_in_form(request, pk=None):
    return render(request, 'inventory/stock_in_form.html', {'stock_document_id': pk})


def stock_out_list(request):
    return render(request, 'inventory/stock_out_list.html')


def stock_out_form(request, pk=None):
    return render(request, 'inventory/stock_out_form.html', {'stock_document_id': pk})


def transfer_list(request):
    return render(request, 'inventory/transfer_list.html')


def transfer_form(request):
    return render(request, 'inventory/transfer_form.html')


def check_list(request):
    return render(request, 'inventory/check_list.html')


def check_form(request):
    return render(request, 'inventory/check_form.html')
