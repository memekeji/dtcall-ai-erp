# -*- coding: utf-8 -*-
"""inventory 域查询 handler（自 apps/ai/services/query_service.py 原样搬移）。"""

"""
通用查询服务
负责处理用户查询，包括意图识别、查询生成、权限检查和结果处理
"""

import logging
import json
import re
from datetime import timedelta
from typing import Dict, Any
from django.db import models
from django.db.models import Q
from django.contrib.auth import get_user_model
from django.contrib.auth.models import User
from django.core.serializers.json import DjangoJSONEncoder
from django.utils import timezone

from apps.ai.services.permission_guard import build_csv_membership_q

from apps.ai.services.query_handlers._shared import get_default_page_size, logger


class InventoryMixin:
    def _extract_warehouse_entities(self, query_lower, entities):
        warehouse_type_mapping = {
            '主仓': 'main',
            '主仓库': 'main',
            '分仓': 'branch',
            '分仓库': 'branch',
            '虚拟仓': 'virtual',
            '虚拟仓库': 'virtual',
            '生产仓': 'production',
            '生产仓库': 'production',
            '质检仓': 'quality',
            '质检仓库': 'quality',
        }
        for keyword, warehouse_type in warehouse_type_mapping.items():
            if keyword in query_lower:
                entities['warehouse_type'] = warehouse_type
                break

    def _extract_stock_movement_entities(self, query_lower, entities, direction):
        if direction == 'in':
            type_mapping = {
                '采购入库': 'purchase',
                '生产入库': 'production',
                '退货入库': 'return',
                '调拨入库': 'transfer',
                '其他入库': 'other',
            }
        else:
            type_mapping = {
                '销售出库': 'sale',
                '生产领料': 'production',
                '生产出库': 'production',
                '调拨出库': 'transfer',
                '报废出库': 'scrap',
                '其他出库': 'other',
            }
        for keyword, stock_type in type_mapping.items():
            if keyword in query_lower:
                entities['stock_type'] = stock_type
                break

    def _extract_inventory_entities(self, query_lower, entities):
        if '锁定' in query_lower:
            entities['status'] = 'locked'
        elif '隔离' in query_lower or '待检' in query_lower:
            entities['status'] = 'quarantine'
        elif '正常' in query_lower or '可用' in query_lower:
            entities['status'] = 'normal'

    def handle_supplier_count(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.contract.models import Supplier
        count = self._apply_active_status_filter(Supplier.objects.all(), entities, 'is_active').count()
        return {
            'type': 'count',
            'value': count,
            'data_type': 'supplier'
        }

    def handle_supplier_list(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.contract.models import Supplier
        queryset = self._apply_active_status_filter(Supplier.objects.all(), entities, 'is_active')
        suppliers = queryset[self._page_slice(entities)]
        supplier_list = [{
            'id': supplier.id,
            'code': supplier.code,
            'name': supplier.name,
            'contact_person': supplier.contact_person,
            'contact_phone': supplier.contact_phone,
            'is_active': supplier.is_active
        } for supplier in suppliers]
        return {
            'type': 'list',
            'items': supplier_list,
            'total': queryset.count(),
            'data_type': 'supplier'
        }

    def handle_product_count(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.contract.models import Product
        count = Product.objects.filter(delete_time__isnull=True).count()
        return {
            'type': 'count',
            'value': count,
            'data_type': 'product'
        }

    def handle_product_list(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.contract.models import Product
        products = Product.objects.filter(delete_time__isnull=True)[self._page_slice(entities)]
        product_list = [{
            'id': product.id,
            'code': product.code,
            'name': product.name,
            'specs': product.specs,
            'unit': product.unit,
            'price': product.price
        } for product in products]
        return {
            'type': 'list',
            'items': product_list,
            'total': Product.objects.filter(delete_time__isnull=True).count(),
            'data_type': 'product'
        }

    def handle_inventory_count(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.inventory.access import inventory_scope
        from apps.inventory.models import Inventory
        count = self._apply_inventory_filters(
            inventory_scope(user, Inventory.objects.all()), entities).count()
        return {
            'type': 'count',
            'value': count,
            'data_type': 'inventory'
        }

    def handle_inventory_list(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.inventory.access import inventory_scope
        from apps.inventory.models import Inventory
        queryset = self._apply_inventory_filters(
            inventory_scope(
                user, Inventory.objects.select_related('item', 'warehouse', 'location').all()),
            entities,
        )
        inventories = queryset[self._page_slice(entities)]
        inventory_list = [{
            'id': inventory.id,
            'item_code': inventory.item.code,
            'item_name': inventory.item.name,
            'warehouse': inventory.warehouse.name,
            'location': inventory.location.name if inventory.location else '',
            'available_quantity': inventory.available_quantity
        } for inventory in inventories]
        return {
            'type': 'list',
            'items': inventory_list,
            'total': queryset.count(),
            'data_type': 'inventory'
        }

    def handle_warehouse_count(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.inventory.access import warehouse_scope
        from apps.inventory.models import Warehouse
        queryset = self._apply_warehouse_filters(warehouse_scope(user), entities)
        return {
            'type': 'count',
            'value': queryset.count(),
            'data_type': 'warehouse'
        }

    def handle_warehouse_list(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.inventory.access import warehouse_scope
        from apps.inventory.models import Warehouse
        queryset = self._apply_warehouse_filters(
            warehouse_scope(user), entities).order_by('code')
        items = [{
            'id': warehouse.id,
            'name': warehouse.name,
            'code': warehouse.code,
            'address': warehouse.address,
            'status': warehouse.get_status_display() if hasattr(warehouse, 'get_status_display') else warehouse.status,
        } for warehouse in queryset[self._page_slice(entities)]]
        return {
            'type': 'list',
            'items': items,
            'total': queryset.count(),
            'data_type': 'warehouse'
        }

    def handle_stockin_count(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.inventory.models import StockIn
        queryset = self._apply_stock_movement_filters(
            self._scope_inventory_movement_queryset(StockIn.objects.all(), user), entities)
        return {
            'type': 'count',
            'value': queryset.count(),
            'data_type': 'stockin'
        }

    def handle_stockin_list(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.inventory.models import StockIn
        queryset = self._apply_stock_movement_filters(
            self._scope_inventory_movement_queryset(
                StockIn.objects.select_related('warehouse', 'supplier').order_by('-create_time'), user),
            entities,
        )
        items = [{
            'id': stock_in.id,
            'stock_in_no': stock_in.code,
            'stock_in_type': stock_in.get_stock_in_type_display() if hasattr(stock_in, 'get_stock_in_type_display') else stock_in.stock_in_type,
            'warehouse_name': stock_in.warehouse.name if stock_in.warehouse else '',
            'supplier_name': stock_in.supplier.name if stock_in.supplier else '',
            'total_amount': stock_in.total_amount,
            'total_quantity': stock_in.total_quantity,
            'status': stock_in.get_status_display() if hasattr(stock_in, 'get_status_display') else stock_in.status,
        } for stock_in in queryset[self._page_slice(entities)]]
        return {
            'type': 'list',
            'items': items,
            'total': queryset.count(),
            'data_type': 'stockin'
        }

    def handle_stockout_count(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.inventory.models import StockOut
        queryset = self._apply_stock_movement_filters(
            self._scope_inventory_movement_queryset(StockOut.objects.all(), user), entities)
        return {
            'type': 'count',
            'value': queryset.count(),
            'data_type': 'stockout'
        }

    def handle_stockout_list(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.inventory.models import StockOut
        queryset = self._apply_stock_movement_filters(
            self._scope_inventory_movement_queryset(
                StockOut.objects.select_related('warehouse', 'customer').order_by('-create_time'), user),
            entities,
        )
        items = [{
            'id': stock_out.id,
            'stock_out_no': stock_out.code,
            'stock_out_type': stock_out.get_stock_out_type_display() if hasattr(stock_out, 'get_stock_out_type_display') else stock_out.stock_out_type,
            'warehouse_name': stock_out.warehouse.name if stock_out.warehouse else '',
            'customer_name': stock_out.customer.name if stock_out.customer else '',
            'total_amount': stock_out.total_amount,
            'total_quantity': stock_out.total_quantity,
            'status': stock_out.get_status_display() if hasattr(stock_out, 'get_status_display') else stock_out.status,
        } for stock_out in queryset[self._page_slice(entities)]]
        return {
            'type': 'list',
            'items': items,
            'total': queryset.count(),
            'data_type': 'stockout'
        }

    def handle_alert_count(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.inventory.access import inventory_alert_scope
        from apps.inventory.models import InventoryAlert
        return {
            'type': 'count',
            'value': self._filter_alert_queryset(
                inventory_alert_scope(user, InventoryAlert.objects.all()), entities).count(),
            'data_type': 'alert'
        }

    def handle_alert_list(
            self, entities: Dict[str, Any], user: User) -> Dict[str, Any]:
        from apps.inventory.access import inventory_alert_scope
        from apps.inventory.models import InventoryAlert
        queryset = self._filter_alert_queryset(
            inventory_alert_scope(
                user,
                InventoryAlert.objects.select_related(
                    'item', 'warehouse', 'handler').order_by('-create_time'),
            ),
            entities,
        )
        items = [{
            'id': alert.id,
            'product_name': alert.item.name if alert.item else '',
            'product_code': alert.item.code if alert.item else '',
            'warehouse_name': alert.warehouse.name if alert.warehouse else '',
            'alert_type': alert.get_alert_type_display() if hasattr(alert, 'get_alert_type_display') else alert.alert_type,
            'current_quantity': alert.current_quantity,
            'threshold_value': alert.threshold_value,
            'status': '已处理' if alert.status == 2 else ('已忽略' if alert.status == 3 else '未处理'),
        } for alert in queryset[self._page_slice(entities)]]
        return {
            'type': 'list',
            'items': items,
            'total': queryset.count(),
            'data_type': 'alert'
        }

    def _filter_alert_queryset(self, queryset, entities: Dict[str, Any]):
        status = (entities or {}).get('status')
        status_mapping = {
            'pending': 1,
            '未处理': 1,
            'processed': 2,
            '已处理': 2,
            'ignored': 3,
            '已忽略': 3,
        }
        mapped_status = status_mapping.get(status)
        if mapped_status is not None:
            queryset = queryset.filter(status=mapped_status)
        return queryset

