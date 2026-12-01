from decimal import Decimal, InvalidOperation
from datetime import timedelta
import csv

from django.shortcuts import render, get_object_or_404
from django.http import HttpResponse, JsonResponse
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db import transaction, IntegrityError
from django.db.models import Sum, Count, Q
from django.utils import timezone
from django.utils.dateparse import parse_date
import json
import logging
import hashlib
import zipfile
from io import BytesIO
from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException

from apps.user.models import Admin
from apps.customer.models import Customer
from .models import (
    Warehouse, WarehouseLocation, InventoryCategory, InventoryItem,
    Inventory, StockTransaction, StockIn, StockInItem, StockOut, StockOutItem,
    StockTransfer, StockTransferItem, StockCheck, StockCheckItem, PurchaseOrder, PurchaseOrderItem,
    SalesOrder, SalesOrderItem, InventoryCostAdjustment, InventoryAccountingProfile,
    InventoryAlert, Shipment, CargoAllocation,
    DeliveryNote, DeliveryNoteFee, TransportFee, CargoInsuranceTask,
    WarehouseFeeRule, LogisticsChargeBill, FrameworkSettlement,
    ContractDeposit, QualityClaim, CargoLoan, CargoRepurchase,
)
from .fulfillment import (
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
from apps.finance.models import ChartOfAccount, LedgerVoucher, LedgerVoucherLine
from .forms import (
    WarehouseForm,
    WarehouseLocationForm,
    InventoryCategoryForm,
    InventoryItemForm,
    StockInForm,
    StockInItemForm,
    StockOutForm,
    StockOutItemForm)

logger = logging.getLogger(__name__)


def filter_logistics_charge_bills(params):
    """Apply the shared bill filters used by the list and CSV export endpoints."""
    queryset = LogisticsChargeBill.objects.select_related(
        'warehouse', 'customer', 'sales_order', 'delivery_note'
    )
    for field in ('warehouse_id', 'customer_id', 'sales_order_id', 'delivery_note_id', 'fee_type', 'status'):
        value = params.get(field)
        if value:
            if field.endswith('_id'):
                try:
                    value = int(value)
                except (TypeError, ValueError):
                    raise ValidationError('关联筛选条件必须为有效编号')
                if value < 1:
                    raise ValidationError('关联筛选条件必须为有效编号')
            queryset = queryset.filter(**{field: value})
    for field, lookup in (
        ('customer', 'customer__name__icontains'),
        ('sales_order', 'sales_order__code__icontains'),
        ('delivery_note', 'delivery_note__code__icontains'),
    ):
        value = params.get(field)
        if value:
            queryset = queryset.filter(**{lookup: value.strip()})

    start_date = params.get('start_date')
    end_date = params.get('end_date')
    if start_date:
        start_date = parse_date(start_date)
        if start_date is None:
            raise ValidationError('开始日期格式无效')
    if end_date:
        end_date = parse_date(end_date)
        if end_date is None:
            raise ValidationError('结束日期格式无效')
    if start_date and end_date and start_date > end_date:
        raise ValidationError('开始日期不能晚于结束日期')
    if start_date:
        queryset = queryset.filter(period_end__gte=start_date)
    if end_date:
        queryset = queryset.filter(period_start__lte=end_date)
    return queryset.order_by('-period_end', '-id')


def csv_safe_cell(value):
    value = str(value if value is not None else '')
    return "'" + value if value.lstrip().startswith(('=', '+', '-', '@')) else value


def get_default_warehouse():
    try:
        return Warehouse.objects.filter(status=1).first()
    except Exception as e:
        logger.error(f"获取默认仓库失败: {e}")
        return None


def generate_code(prefix):
    now = timezone.now()
    code = f"{prefix}{now.strftime('%Y%m%d%H%M%S%f')}"
    return code


def get_request_data(request):
    try:
        return json.loads(request.body or '{}')
    except (TypeError, ValueError, json.JSONDecodeError):
        raise ValueError('请求数据不是有效的 JSON')


def update_purchase_order_receipt_totals(order):
    order_lines = list(order.items.select_for_update())
    order.received_quantity = sum(
        (line.received_quantity for line in order_lines), Decimal('0'))
    order.received_amount = sum(
        (line.received_quantity * line.unit_price for line in order_lines), Decimal('0'))
    order.actual_date = timezone.now().date()
    order.status = 4 if all(
        line.received_quantity >= line.quantity for line in order_lines) else 3
    order.save(update_fields=[
        'received_quantity', 'received_amount', 'actual_date', 'status'])


def update_sales_order_shipment_totals(order):
    order_lines = list(order.items.select_for_update())
    order.shipped_quantity = sum(
        (line.shipped_quantity for line in order_lines), Decimal('0'))
    order.shipped_amount = sum(
        (line.amount * line.shipped_quantity / line.quantity
         for line in order_lines if line.quantity), Decimal('0'))
    order.actual_date = timezone.now().date()
    if all(line.shipped_quantity >= line.quantity for line in order_lines):
        order.status = 4
    elif any(line.shipped_quantity > 0 for line in order_lines):
        order.status = 3
    else:
        order.status = 2
    order.save(update_fields=[
        'shipped_quantity', 'shipped_amount', 'actual_date', 'status'])


def create_inventory_voucher(source_type, source_id, code, summary, amount, debit_field, credit_field):
    """Create a balanced draft voucher once, when a complete mapping is enabled."""
    amount = Decimal(str(amount or '0')).quantize(Decimal('0.01'))
    if amount <= 0:
        return None
    profile = InventoryAccountingProfile.objects.filter(is_active=True).order_by('id').first()
    if not profile or not profile.is_complete():
        return None
    debit_account = getattr(profile, f'{debit_field}_id')
    credit_account = getattr(profile, f'{credit_field}_id')
    voucher = LedgerVoucher.objects.filter(source_type=source_type, source_id=source_id).first()
    if voucher:
        return voucher
    voucher = LedgerVoucher.objects.create(
        voucher_no=f'INV-{code}', voucher_date=timezone.now().date(), summary=summary,
        debit_amount=amount, credit_amount=amount, source_type=source_type,
        source_id=source_id, status='draft', create_time=int(timezone.now().timestamp()),
    )
    LedgerVoucherLine.objects.bulk_create([
        LedgerVoucherLine(
            voucher=voucher, account_id=debit_account, summary=summary,
            debit_amount=amount, credit_amount=Decimal('0'),
            create_time=int(timezone.now().timestamp())),
        LedgerVoucherLine(
            voucher=voucher, account_id=credit_account, summary=summary,
            debit_amount=Decimal('0'), credit_amount=amount,
            create_time=int(timezone.now().timestamp())),
    ])
    return voucher


def get_request_admin(request):
    """Return the authenticated inventory operator when present."""
    user = getattr(request, 'user', None)
    if isinstance(user, Admin) and user.pk:
        return user
    admin_id = request.session.get('admin_id') if hasattr(request, 'session') else None
    return Admin.objects.filter(pk=admin_id).first() if admin_id else None


class InventoryMixin:
    default_page_size = 20
    max_page_size = 100

    @classmethod
    def as_view(cls, actions):
        def view(request, *args, **kwargs):
            action = actions.get(request.method.lower())
            if not action:
                return JsonResponse({'code': 405, 'msg': '请求方法不支持'}, status=405)
            handler = getattr(cls(), action)
            return handler(request, *args, **kwargs)
        return login_required(view)

    def get_queryset(self, model, request):
        queryset = model.objects.all()
        return queryset

    def paginate_queryset(self, request, queryset):
        """Paginate Layui table requests while preserving selector API compatibility."""
        if 'page' not in request.GET:
            return queryset, queryset.count()

        def get_positive_int(value, default, maximum=None):
            try:
                value = int(value)
            except (TypeError, ValueError):
                return default
            if value < 1:
                return default
            return min(value, maximum) if maximum else value

        page = get_positive_int(request.GET.get('page'), 1)
        limit = get_positive_int(
            request.GET.get('limit'), self.default_page_size, self.max_page_size)
        total = queryset.count()
        offset = (page - 1) * limit
        return queryset[offset:offset + limit], total


class WarehouseView(InventoryMixin):
    def list(self, request):
        warehouses = Warehouse.objects.select_related('manager').order_by('code')
        warehouses, total = self.paginate_queryset(request, warehouses)
        data = [{
            'id': w.id,
            'name': w.name,
            'code': w.code,
            'warehouse_type': w.get_warehouse_type_display(),
            'address': w.address,
            'manager': w.manager.name if w.manager else '',
            'phone': w.phone,
            'status': w.status,
            'status_display': '启用' if w.status == 1 else '禁用',
            'is_default': w.is_default,
            'usage_rate': float(w.usage_rate),
            'remark': w.remark,
            'create_time': w.create_time.strftime('%Y-%m-%d %H:%M:%S'),
        } for w in warehouses]
        return JsonResponse({'code': 0, 'msg': 'success',
                            'data': data, 'count': total})

    def get(self, request, pk=None):
        if pk:
            warehouse = get_object_or_404(Warehouse, pk=pk)
            data = {
                'id': warehouse.id,
                'name': warehouse.name,
                'code': warehouse.code,
                'warehouse_type': warehouse.warehouse_type,
                'address': warehouse.address,
                'manager_id': warehouse.manager_id,
                'manager': warehouse.manager.name if warehouse.manager else '',
                'phone': warehouse.phone,
                'email': warehouse.email,
                'capacity': str(warehouse.capacity),
                'used_capacity': str(warehouse.used_capacity),
                'status': warehouse.status,
                'is_default': warehouse.is_default,
                'remark': warehouse.remark,
            }
            return JsonResponse({'code': 0, 'msg': 'success', 'data': data})
        else:
            return self.list(request)

    def create(self, request):
        try:
            data = json.loads(request.body)
            form = WarehouseForm(data)
            if form.is_valid():
                warehouse = form.save()
                if data.get('is_default', False):
                    Warehouse.objects.filter(
                        ~Q(pk=warehouse.pk), is_default=True).update(is_default=False)
                return JsonResponse(
                    {'code': 0, 'msg': '创建成功', 'data': {'id': warehouse.id}})
            return JsonResponse({'code': 1, 'msg': form.errors})
        except Exception as e:
            logger.error(f"创建仓库失败: {e}")
            return JsonResponse({'code': 1, 'msg': str(e)})

    def update(self, request, pk):
        try:
            warehouse = get_object_or_404(Warehouse, pk=pk)
            data = json.loads(request.body)
            form = WarehouseForm(data, instance=warehouse)
            if form.is_valid():
                warehouse = form.save()
                if data.get('is_default', False):
                    Warehouse.objects.filter(
                        ~Q(pk=warehouse.pk), is_default=True).update(is_default=False)
                return JsonResponse(
                    {'code': 0, 'msg': '更新成功', 'data': {'id': warehouse.id}})
            return JsonResponse({'code': 1, 'msg': form.errors})
        except Exception as e:
            logger.error(f"更新仓库失败: {e}")
            return JsonResponse({'code': 1, 'msg': str(e)})

    def delete(self, request, pk):
        try:
            warehouse = get_object_or_404(Warehouse, pk=pk)
            inventory_count = Inventory.objects.filter(
                warehouse=warehouse).count()
            if inventory_count > 0:
                return JsonResponse(
                    {'code': 1, 'msg': f'该仓库下有{inventory_count}条库存记录，无法删除'})
            warehouse.delete()
            return JsonResponse({'code': 0, 'msg': '删除成功'})
        except Exception as e:
            logger.error(f"删除仓库失败: {e}")
            return JsonResponse({'code': 1, 'msg': str(e)})


class WarehouseFeeRuleView(InventoryMixin):
    """Return fee rules effective during the requested inventory period."""

    def list(self, request, pk):
        start_text = request.GET.get('start_date')
        end_text = request.GET.get('end_date')
        try:
            start_date = parse_date(start_text) if start_text else None
            end_date = parse_date(end_text) if end_text else None
        except (TypeError, ValueError):
            return JsonResponse({'code': 1, 'msg': '日期格式无效'}, status=400)
        if (start_text and start_date is None) or (end_text and end_date is None):
            return JsonResponse({'code': 1, 'msg': '日期格式无效'}, status=400)
        if start_date and end_date and start_date > end_date:
            return JsonResponse({'code': 1, 'msg': '开始日期不能晚于结束日期'}, status=400)

        queryset = WarehouseFeeRule.objects.filter(warehouse_id=pk, is_active=True)
        if start_date:
            queryset = queryset.filter(effective_from__lte=end_date or start_date)
        if end_date:
            queryset = queryset.filter(Q(effective_to__isnull=True) | Q(effective_to__gte=start_date or end_date))
        queryset = queryset.order_by('fee_type', '-effective_from', 'id')
        data = [{
            'id': rule.id,
            'fee_type': rule.fee_type,
            'fee_type_display': rule.get_fee_type_display(),
            'free_days': rule.free_days,
            'unit_price': str(rule.unit_price),
            'effective_from': rule.effective_from.isoformat(),
            'effective_to': rule.effective_to.isoformat() if rule.effective_to else '',
            'remark': rule.remark,
        } for rule in queryset]
        return JsonResponse({'code': 0, 'msg': 'success', 'data': data, 'count': len(data)})


class WarehouseLocationView(InventoryMixin):
    def list(self, request):
        warehouse_id = request.GET.get('warehouse_id')
        if warehouse_id:
            locations = WarehouseLocation.objects.filter(
                warehouse_id=warehouse_id).select_related('warehouse', 'parent').order_by('code')
        else:
            locations = WarehouseLocation.objects.select_related(
                'warehouse', 'parent').order_by('code')
        locations, total = self.paginate_queryset(request, locations)
        data = [{
            'id': loc.id,
            'warehouse_id': loc.warehouse_id,
            'warehouse_name': loc.warehouse.name,
            'parent_id': loc.parent_id,
            'parent_name': loc.parent.name if loc.parent else '',
            'name': loc.name,
            'code': loc.code,
            'location_type': loc.get_location_type_display(),
            'capacity': str(loc.capacity),
            'status': loc.status,
            'status_display': '启用' if loc.status == 1 else '禁用',
            'sort': loc.sort,
            'full_path': loc.full_path,
        } for loc in locations]
        return JsonResponse({'code': 0, 'msg': 'success',
                            'data': data, 'count': total})

    def get(self, request, pk=None):
        if pk:
            location = get_object_or_404(WarehouseLocation, pk=pk)
            data = {
                'id': location.id,
                'warehouse_id': location.warehouse_id,
                'parent_id': location.parent_id,
                'name': location.name,
                'code': location.code,
                'location_type': location.location_type,
                'capacity': str(location.capacity),
                'status': location.status,
                'sort': location.sort,
            }
            return JsonResponse({'code': 0, 'msg': 'success', 'data': data})
        else:
            return self.list(request)

    def create(self, request):
        try:
            data = json.loads(request.body)
            form = WarehouseLocationForm(data)
            if form.is_valid():
                location = form.save()
                return JsonResponse(
                    {'code': 0, 'msg': '创建成功', 'data': {'id': location.id}})
            return JsonResponse({'code': 1, 'msg': form.errors})
        except Exception as e:
            logger.error(f"创建库位失败: {e}")
            return JsonResponse({'code': 1, 'msg': str(e)})

    def update(self, request, pk):
        try:
            location = get_object_or_404(WarehouseLocation, pk=pk)
            data = json.loads(request.body)
            form = WarehouseLocationForm(data, instance=location)
            if form.is_valid():
                location = form.save()
                return JsonResponse(
                    {'code': 0, 'msg': '更新成功', 'data': {'id': location.id}})
            return JsonResponse({'code': 1, 'msg': form.errors})
        except Exception as e:
            logger.error(f"更新库位失败: {e}")
            return JsonResponse({'code': 1, 'msg': str(e)})

    def delete(self, request, pk):
        try:
            location = get_object_or_404(WarehouseLocation, pk=pk)
            child_count = WarehouseLocation.objects.filter(
                parent=location).count()
            if child_count > 0:
                return JsonResponse(
                    {'code': 1, 'msg': f'该库位下有{child_count}个子库位，无法删除'})
            inventory_count = Inventory.objects.filter(
                location=location).count()
            if inventory_count > 0:
                return JsonResponse(
                    {'code': 1, 'msg': f'该库位下有{inventory_count}条库存记录，无法删除'})
            location.delete()
            return JsonResponse({'code': 0, 'msg': '删除成功'})
        except Exception as e:
            logger.error(f"删除库位失败: {e}")
            return JsonResponse({'code': 1, 'msg': str(e)})


class InventoryCategoryView(InventoryMixin):
    def list(self, request):
        categories = InventoryCategory.objects.select_related('parent').order_by('code')
        categories, total = self.paginate_queryset(request, categories)
        data = [{
            'id': c.id,
            'name': c.name,
            'code': c.code,
            'category_type': c.get_category_type_display(),
            'parent_id': c.parent_id,
            'parent_name': c.parent.name if c.parent else '',
            'description': c.description,
            'status': c.status,
            'status_display': '启用' if c.status == 1 else '禁用',
            'sort': c.sort,
        } for c in categories]
        return JsonResponse({'code': 0, 'msg': 'success',
                            'data': data, 'count': total})

    def get(self, request, pk=None):
        if pk:
            category = get_object_or_404(InventoryCategory, pk=pk)
            data = {
                'id': category.id,
                'name': category.name,
                'code': category.code,
                'category_type': category.category_type,
                'parent_id': category.parent_id,
                'description': category.description,
                'status': category.status,
                'sort': category.sort,
            }
            return JsonResponse({'code': 0, 'msg': 'success', 'data': data})
        else:
            return self.list(request)

    def create(self, request):
        try:
            data = json.loads(request.body)
            form = InventoryCategoryForm(data)
            if form.is_valid():
                category = form.save()
                return JsonResponse(
                    {'code': 0, 'msg': '创建成功', 'data': {'id': category.id}})
            return JsonResponse({'code': 1, 'msg': form.errors})
        except Exception as e:
            logger.error(f"创建类别失败: {e}")
            return JsonResponse({'code': 1, 'msg': str(e)})

    def update(self, request, pk):
        try:
            category = get_object_or_404(InventoryCategory, pk=pk)
            data = json.loads(request.body)
            form = InventoryCategoryForm(data, instance=category)
            if form.is_valid():
                category = form.save()
                return JsonResponse(
                    {'code': 0, 'msg': '更新成功', 'data': {'id': category.id}})
            return JsonResponse({'code': 1, 'msg': form.errors})
        except Exception as e:
            logger.error(f"更新类别失败: {e}")
            return JsonResponse({'code': 1, 'msg': str(e)})

    def delete(self, request, pk):
        try:
            category = get_object_or_404(InventoryCategory, pk=pk)
            child_count = InventoryCategory.objects.filter(
                parent=category).count()
            if child_count > 0:
                return JsonResponse(
                    {'code': 1, 'msg': f'该类别下有{child_count}个子类别，无法删除'})
            item_count = InventoryItem.objects.filter(
                category=category).count()
            if item_count > 0:
                return JsonResponse(
                    {'code': 1, 'msg': f'该类别下有{item_count}条物料，无法删除'})
            category.delete()
            return JsonResponse({'code': 0, 'msg': '删除成功'})
        except Exception as e:
            logger.error(f"删除类别失败: {e}")
            return JsonResponse({'code': 1, 'msg': str(e)})


class InventoryItemView(InventoryMixin):
    def list(self, request):
        items = InventoryItem.objects.select_related('category').order_by('code')
        code = request.GET.get('code')
        name = request.GET.get('name')
        category_id = request.GET.get('category_id')
        if code:
            items = items.filter(code__icontains=code)
        if name:
            items = items.filter(name__icontains=name)
        if category_id:
            items = items.filter(category_id=category_id)
        items, total = self.paginate_queryset(request, items)
        data = [{
            'id': item.id,
            'name': item.name,
            'code': item.code,
            'category_id': item.category_id,
            'category_name': item.category.name if item.category else '',
            'specification': item.specification,
            'unit': item.unit,
            'standard_cost': str(item.standard_cost),
            'average_cost': str(item.average_cost),
            'latest_cost': str(item.latest_cost),
            'retail_price': str(item.retail_price),
            'wholesale_price': str(item.wholesale_price),
            'min_stock': str(item.min_stock),
            'max_stock': str(item.max_stock),
            'reorder_point': str(item.reorder_point),
            'safety_stock': str(item.safety_stock),
            'status': item.status,
            'status_display': '启用' if item.status == 1 else '禁用',
            'barcode': item.barcode,
            'description': item.description,
        } for item in items]
        return JsonResponse({'code': 0, 'msg': 'success',
                            'data': data, 'count': total})

    def get(self, request, pk=None):
        if pk:
            item = get_object_or_404(InventoryItem, pk=pk)
            data = {
                'id': item.id,
                'name': item.name,
                'code': item.code,
                'category_id': item.category_id,
                'specification': item.specification,
                'unit': item.unit,
                'weight': str(item.weight),
                'length': str(item.length),
                'width': str(item.width),
                'height': str(item.height),
                'barcode': item.barcode,
                'qr_code': item.qr_code,
                'standard_cost': str(item.standard_cost),
                'average_cost': str(item.average_cost),
                'latest_cost': str(item.latest_cost),
                'retail_price': str(item.retail_price),
                'wholesale_price': str(item.wholesale_price),
                'min_stock': str(item.min_stock),
                'max_stock': str(item.max_stock),
                'reorder_point': str(item.reorder_point),
                'safety_stock': str(item.safety_stock),
                'shelf_life': item.shelf_life,
                'status': item.status,
                'image': item.image,
                'description': item.description,
            }
            return JsonResponse({'code': 0, 'msg': 'success', 'data': data})
        else:
            return self.list(request)

    def create(self, request):
        try:
            data = json.loads(request.body)
            form = InventoryItemForm(data)
            if form.is_valid():
                item = form.save()
                return JsonResponse(
                    {'code': 0, 'msg': '创建成功', 'data': {'id': item.id}})
            return JsonResponse({'code': 1, 'msg': form.errors})
        except Exception as e:
            logger.error(f"创建物料失败: {e}")
            return JsonResponse({'code': 1, 'msg': str(e)})

    def update(self, request, pk):
        try:
            item = get_object_or_404(InventoryItem, pk=pk)
            data = json.loads(request.body)
            form = InventoryItemForm(data, instance=item)
            if form.is_valid():
                item = form.save()
                return JsonResponse(
                    {'code': 0, 'msg': '更新成功', 'data': {'id': item.id}})
            return JsonResponse({'code': 1, 'msg': form.errors})
        except Exception as e:
            logger.error(f"更新物料失败: {e}")
            return JsonResponse({'code': 1, 'msg': str(e)})

    def delete(self, request, pk):
        try:
            item = get_object_or_404(InventoryItem, pk=pk)
            inventory_count = Inventory.objects.filter(item=item).count()
            if inventory_count > 0:
                return JsonResponse(
                    {'code': 1, 'msg': f'该物料有{inventory_count}条库存记录，无法删除'})
            item.delete()
            return JsonResponse({'code': 0, 'msg': '删除成功'})
        except Exception as e:
            logger.error(f"删除物料失败: {e}")
            return JsonResponse({'code': 1, 'msg': str(e)})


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
        response.write('\ufeff')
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


class InventoryCostAdjustmentView(InventoryMixin):
    def list(self, request):
        queryset = InventoryCostAdjustment.objects.select_related(
            'inventory__item', 'inventory__warehouse', 'creator', 'approver')
        queryset, count = self.paginate_queryset(request, queryset)
        return JsonResponse({'code': 0, 'msg': 'success', 'count': count, 'data': [{
            'id': adjustment.id,
            'code': adjustment.code,
            'inventory_id': adjustment.inventory_id,
            'item_name': adjustment.inventory.item.name,
            'warehouse_name': adjustment.inventory.warehouse.name,
            'batch_number': adjustment.inventory.batch_number,
            'before_unit_cost': str(adjustment.before_unit_cost),
            'new_unit_cost': str(adjustment.new_unit_cost),
            'quantity': str(adjustment.quantity),
            'adjustment_amount': str(adjustment.adjustment_amount),
            'status': adjustment.status,
            'status_display': adjustment.get_status_display(),
            'remark': adjustment.remark,
            'create_time': adjustment.create_time.strftime('%Y-%m-%d %H:%M:%S'),
        } for adjustment in queryset]})

    @transaction.atomic
    def create(self, request):
        try:
            data = get_request_data(request)
            inventory = get_object_or_404(Inventory.objects.select_for_update(), pk=data.get('inventory_id'))
            new_unit_cost = Decimal(str(data.get('new_unit_cost') or '0'))
            if new_unit_cost < 0:
                raise ValueError('调整后单位成本不能小于 0')
            adjustment = InventoryCostAdjustment.objects.create(
                code=generate_code('COST'),
                inventory=inventory,
                before_unit_cost=inventory.unit_cost,
                new_unit_cost=new_unit_cost,
                quantity=inventory.quantity,
                adjustment_amount=(new_unit_cost - inventory.unit_cost) * inventory.quantity,
                creator=get_request_admin(request),
                remark=data.get('remark', ''),
            )
            return JsonResponse({'code': 0, 'msg': '成本调整单已提交审批', 'data': {'id': adjustment.id}})
        except Exception as exc:
            transaction.set_rollback(True)
            return JsonResponse({'code': 1, 'msg': str(exc)})


    @transaction.atomic
    def approve(self, request, pk):
        try:
            adjustment = get_object_or_404(
                InventoryCostAdjustment.objects.select_for_update().select_related('inventory'), pk=pk)
            if adjustment.status != 'pending':
                return JsonResponse({'code': 1, 'msg': '只有待审批成本调整单可以审批'})
            inventory = Inventory.objects.select_for_update().get(pk=adjustment.inventory_id)
            if inventory.unit_cost != adjustment.before_unit_cost:
                return JsonResponse({'code': 1, 'msg': '库存成本已变化，请重新提交成本调整单'})
            before_cost = inventory.unit_cost
            inventory.unit_cost = adjustment.new_unit_cost
            inventory.last_movement_date = timezone.now()
            inventory.save()
            adjustment.quantity = inventory.quantity
            adjustment.adjustment_amount = (adjustment.new_unit_cost - before_cost) * inventory.quantity
            adjustment.status = 'approved'
            adjustment.approver = get_request_admin(request)
            adjustment.approve_time = timezone.now()
            adjustment.save(update_fields=[
                'quantity', 'adjustment_amount', 'status', 'approver', 'approve_time', 'update_time'])
            StockTransaction.objects.create(
                transaction_type='adjustment', transaction_code=adjustment.code,
                item=inventory.item, warehouse=inventory.warehouse, location=inventory.location,
                batch_number=inventory.batch_number, quantity=Decimal('0'),
                unit_cost=adjustment.new_unit_cost, total_cost=adjustment.adjustment_amount,
                before_quantity=inventory.quantity, after_quantity=inventory.quantity,
                reference_type='InventoryCostAdjustment', reference_id=adjustment.id,
                reference_code=adjustment.code, operator=adjustment.approver,
                remark=adjustment.remark or '库存批次成本审批调整',
            )
            if adjustment.adjustment_amount >= 0:
                debit_field, credit_field = 'inventory_account', 'cost_variance_account'
            else:
                debit_field, credit_field = 'cost_variance_account', 'inventory_account'
            create_inventory_voucher(
                'inventory_cost_adjustment', adjustment.id, adjustment.code,
                f'库存成本调整 {adjustment.code}', abs(adjustment.adjustment_amount),
                debit_field, credit_field)
            return JsonResponse({'code': 0, 'msg': '成本调整已审批并生效'})
        except Exception as exc:
            transaction.set_rollback(True)
            return JsonResponse({'code': 1, 'msg': str(exc)})


class InventoryAccountingProfileView(InventoryMixin):
    def get(self, request):
        profile = InventoryAccountingProfile.objects.order_by('id').first()
        accounts = ChartOfAccount.objects.filter(status='active').order_by('code')
        return JsonResponse({'code': 0, 'msg': 'success', 'data': {
            'profile': {
                'id': profile.id if profile else None,
                'inventory_account_id': profile.inventory_account_id if profile else None,
                'purchase_clearing_account_id': profile.purchase_clearing_account_id if profile else None,
                'cost_of_sales_account_id': profile.cost_of_sales_account_id if profile else None,
                'cost_variance_account_id': profile.cost_variance_account_id if profile else None,
                'is_active': profile.is_active if profile else False,
            },
            'accounts': [{'id': account.id, 'code': account.code, 'name': account.name}
                         for account in accounts],
        }})

    @transaction.atomic
    def update(self, request):
        try:
            data = get_request_data(request)
            account_fields = [
                'inventory_account_id', 'purchase_clearing_account_id',
                'cost_of_sales_account_id', 'cost_variance_account_id',
            ]
            account_ids = [data.get(field) for field in account_fields]
            if any(not account_id for account_id in account_ids):
                raise ValueError('请完整配置存货、采购暂估、主营业务成本和成本差异科目')
            if ChartOfAccount.objects.filter(id__in=account_ids, status='active').count() != 4:
                raise ValueError('所选会计科目不存在或已停用')
            profile = InventoryAccountingProfile.objects.order_by('id').first()
            if not profile:
                profile = InventoryAccountingProfile.objects.create()
            for field in account_fields:
                setattr(profile, field, data[field])
            profile.is_active = bool(data.get('is_active', True))
            profile.save(update_fields=account_fields + ['is_active', 'update_time'])
            return JsonResponse({'code': 0, 'msg': '库存会计配置已保存'})
        except Exception as exc:
            transaction.set_rollback(True)
            return JsonResponse({'code': 1, 'msg': str(exc)})


class InventoryAlertView(InventoryMixin):
    def list(self, request):
        queryset = InventoryAlert.objects.select_related(
            'item', 'warehouse', 'handler').all()

        alert_type = request.GET.get('alert_type')
        status = request.GET.get('status')

        if alert_type:
            queryset = queryset.filter(alert_type=alert_type)
        if status:
            queryset = queryset.filter(status=status)

        queryset, count = self.paginate_queryset(request, queryset)

        data = [{
            'id': alert.id,
            'item_id': alert.item_id,
            'item_code': alert.item.code,
            'item_name': alert.item.name,
            'warehouse_id': alert.warehouse_id,
            'warehouse_name': alert.warehouse.name,
            'batch_number': alert.batch_number,
            'expiry_date': alert.expiry_date.isoformat() if alert.expiry_date else '',
            'alert_type': alert.alert_type,
            'alert_type_display': alert.get_alert_type_display(),
            'current_quantity': str(alert.current_quantity),
            'threshold_value': str(alert.threshold_value),
            'message': alert.message,
            'status': alert.status,
            'status_display': '已处理' if alert.status == 2 else ('已忽略' if alert.status == 3 else '未处理'),
            'handler_name': alert.handler.name if alert.handler else '',
            'handle_time': alert.handle_time.strftime('%Y-%m-%d %H:%M:%S') if alert.handle_time else '',
            'create_time': alert.create_time.strftime('%Y-%m-%d %H:%M:%S'),
        } for alert in queryset]

        return JsonResponse({'code': 0, 'msg': 'success',
                            'data': data, 'count': count})

    @transaction.atomic
    def handle(self, request, pk):
        try:
            data = get_request_data(request)
            alert = get_object_or_404(InventoryAlert.objects.select_for_update(), pk=pk)
            if alert.status != 1:
                return JsonResponse({'code': 1, 'msg': '该预警已处理'})
            alert.status = 2
            alert.handler = get_request_admin(request)
            alert.handle_time = timezone.now()
            alert.handle_remark = data.get('remark', '')
            alert.save(update_fields=['status', 'handler', 'handle_time', 'handle_remark'])
            return JsonResponse({'code': 0, 'msg': '预警已处理'})
        except Exception as exc:
            transaction.set_rollback(True)
            return JsonResponse({'code': 1, 'msg': str(exc)})

    @transaction.atomic
    def refresh_expiring(self, request):
        try:
            data = get_request_data(request)
            days = int(data.get('days', 30))
            if days < 0:
                raise ValueError('预警天数不能小于 0')
            threshold = timezone.now().date() + timedelta(days=days)
            inventories = Inventory.objects.select_for_update().select_related(
                'item', 'warehouse').filter(
                quantity__gt=0,
                expiry_date__isnull=False,
                expiry_date__lte=threshold,
            )
            created_count = 0
            for inventory in inventories:
                message = (
                    f'批次 {inventory.batch_number or "未标记"} 将于 '
                    f'{inventory.expiry_date:%Y-%m-%d} 到期，当前库存 {inventory.quantity}')
                alert, created = InventoryAlert.objects.get_or_create(
                    item=inventory.item,
                    warehouse=inventory.warehouse,
                    batch_number=inventory.batch_number,
                    alert_type='expiring',
                    status=1,
                    defaults={
                        'expiry_date': inventory.expiry_date,
                        'current_quantity': inventory.quantity,
                        'threshold_value': days,
                        'message': message,
                    },
                )
                if not created:
                    alert.expiry_date = inventory.expiry_date
                    alert.current_quantity = inventory.quantity
                    alert.threshold_value = days
                    alert.message = message
                    alert.save(update_fields=[
                        'expiry_date', 'current_quantity', 'threshold_value', 'message'])
                created_count += int(created)
            return JsonResponse({
                'code': 0,
                'msg': '效期预警已刷新',
                'data': {'count': inventories.count(), 'created': created_count, 'days': days},
            })
        except Exception as exc:
            transaction.set_rollback(True)
            return JsonResponse({'code': 1, 'msg': str(exc)})


class InventoryReportView(InventoryMixin):
    def summary(self, request):
        try:
            warehouse_id = request.GET.get('warehouse_id')
            category_id = request.GET.get('category_id')

            queryset = Inventory.objects.select_related('item', 'warehouse')

            if warehouse_id:
                queryset = queryset.filter(warehouse_id=warehouse_id)
            if category_id:
                queryset = queryset.filter(item__category_id=category_id)

            summary = queryset.aggregate(
                total_items=Count('id', distinct=True),
                total_quantity=Sum('quantity'),
                total_value=Sum('total_cost')
            )

            by_category = queryset.values('item__category__name').annotate(
                quantity=Sum('quantity'),
                value=Sum('total_cost')
            )

            by_warehouse = queryset.values('warehouse__name').annotate(
                quantity=Sum('quantity'),
                value=Sum('total_cost')
            )

            data = {
                'summary': {
                    'total_items': summary['total_items'] or 0,
                    'total_quantity': str(summary['total_quantity'] or 0),
                    'total_value': str(summary['total_value'] or 0),
                },
                'by_category': list(by_category),
                'by_warehouse': list(by_warehouse),
            }

            return JsonResponse({'code': 0, 'msg': 'success', 'data': data})
        except Exception as e:
            logger.error(f"生成库存汇总报表失败: {e}")
            return JsonResponse({'code': 1, 'msg': str(e)})

    def transaction(self, request):
        try:
            start_date = request.GET.get('start_date')
            end_date = request.GET.get('end_date')
            transaction_type = request.GET.get('transaction_type')

            queryset = StockTransaction.objects.select_related(
                'item', 'warehouse')

            if start_date:
                queryset = queryset.filter(create_time__gte=start_date)
            if end_date:
                queryset = queryset.filter(create_time__lte=end_date)
            if transaction_type:
                queryset = queryset.filter(transaction_type=transaction_type)

            queryset = queryset.order_by('-create_time')

            summary = queryset.aggregate(
                total_in=Sum(
                    'quantity', filter=Q(
                        transaction_type='stock_in')), total_out=Sum(
                    'quantity', filter=Q(
                        transaction_type='stock_out')), )

            summary_data = {
                'total_in': str(summary['total_in'] or 0),
                'total_out': str(summary['total_out'] or 0),
            }

            def serialize_transaction(t):
                return {
                    'id': t.id,
                    'transaction_type': t.transaction_type,
                    'transaction_type_display': t.get_transaction_type_display(),
                    'transaction_code': t.transaction_code,
                    'item_code': t.item.code,
                    'item_name': t.item.name,
                    'warehouse_name': t.warehouse.name,
                    'quantity': str(t.quantity),
                    'before_quantity': str(t.before_quantity),
                    'after_quantity': str(t.after_quantity),
                    'operator_name': t.operator.name if t.operator else '',
                    'create_time': t.create_time.strftime('%Y-%m-%d %H:%M:%S'),
                }

            if 'page' in request.GET:
                page_queryset, count = self.paginate_queryset(request, queryset)
                return JsonResponse({
                    'code': 0,
                    'msg': 'success',
                    'count': count,
                    'data': [serialize_transaction(t) for t in page_queryset],
                })

            return JsonResponse({'code': 0, 'msg': 'success', 'data': {
                'summary': summary_data,
                'transactions': [serialize_transaction(t) for t in queryset[:100]],
            }})
        except Exception as e:
            logger.error(f"生成库存变动报表失败: {e}")
            return JsonResponse({'code': 1, 'msg': str(e)})

    def valuation(self, request):
        queryset = Inventory.objects.select_related('item', 'warehouse', 'location').filter(quantity__gt=0)
        warehouse_id = request.GET.get('warehouse_id')
        if warehouse_id:
            queryset = queryset.filter(warehouse_id=warehouse_id)
        data = [{
            'inventory_id': inventory.id,
            'item_code': inventory.item.code,
            'item_name': inventory.item.name,
            'warehouse_name': inventory.warehouse.name,
            'location_name': inventory.location.name if inventory.location else '',
            'batch_number': inventory.batch_number,
            'quantity': str(inventory.quantity),
            'locked_quantity': str(inventory.locked_quantity),
            'available_quantity': str(inventory.available_quantity),
            'unit_cost': str(inventory.unit_cost),
            'total_cost': str(inventory.total_cost),
            'expiry_date': inventory.expiry_date.isoformat() if inventory.expiry_date else '',
        } for inventory in queryset]
        total_value = sum((inventory.total_cost for inventory in queryset), Decimal('0'))
        return JsonResponse({'code': 0, 'msg': 'success', 'data': {
            'total_value': str(total_value), 'batches': data}})


def inventory_dashboard(request):
    return render(request, 'inventory/dashboard.html')


def warehouse_list(request):
    return render(request, 'inventory/warehouse_list.html')


def warehouse_form(request):
    return render(request, 'inventory/warehouse_form.html')


def location_list(request):
    return render(request, 'inventory/location_list.html')


def location_form(request):
    return render(request, 'inventory/location_form.html')


def category_list(request):
    return render(request, 'inventory/category_list.html')


def category_form(request):
    return render(request, 'inventory/category_form.html')


def item_list(request):
    return render(request, 'inventory/item_list.html')


def item_form(request):
    return render(request, 'inventory/item_form.html')


@login_required
def logistics_charge_list(request):
    return render(request, 'inventory/logistics_charge_list.html')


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


def purchase_order_list(request):
    return render(request, 'inventory/purchase_order_list.html')


def purchase_order_form(request):
    return render(request, 'inventory/purchase_order_form.html')


def sales_order_list(request):
    return render(request, 'inventory/sales_order_list.html')


def sales_order_form(request):
    return render(request, 'inventory/sales_order_form.html')


def cost_adjustment_list(request):
    return render(request, 'inventory/cost_adjustment_list.html')


def accounting_profile(request):
    return render(request, 'inventory/accounting_profile.html')


def alert_list(request):
    return render(request, 'inventory/alert_list.html')


def report_summary(request):
    return render(request, 'inventory/report_summary.html')


def report_transaction(request):
    return render(request, 'inventory/report_transaction.html')
