import json
import logging

from django.shortcuts import render, get_object_or_404
from django.http import JsonResponse
from django.db.models import Q

from ..models import (
    Warehouse, WarehouseLocation, InventoryCategory, InventoryItem, Inventory,
    WarehouseFeeRule,
)
from ..forms import (
    WarehouseForm,
    WarehouseLocationForm,
    InventoryCategoryForm,
    InventoryItemForm,
)
from django.utils.dateparse import parse_date
from ._shared import *

logger = logging.getLogger('apps.inventory.views')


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
