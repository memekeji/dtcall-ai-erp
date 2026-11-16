"""Inventory native MCP operation catalogue.

The catalogue deliberately points at the existing Django views.  The MCP
runtime is responsible for authentication, permission checks and confirmation;
this module only describes the stable operation surface and strict inputs.
"""

from apps.inventory.forms import (
    InventoryCategoryForm, InventoryItemForm, WarehouseForm, WarehouseLocationForm,
)


def _object(properties=None, required=()):
    return {
        'type': 'object',
        'properties': properties or {},
        'required': list(required),
        'additionalProperties': False,
    }


def _page(extra=None):
    properties = {
        'page': {'type': 'integer', 'minimum': 1, 'default': 1},
        'limit': {'type': 'integer', 'minimum': 1, 'maximum': 100, 'default': 20},
    }
    properties.update(extra or {})
    return _object(properties)


_ID = {'type': 'integer', 'minimum': 1}
_OPTIONAL_ID = {'type': ['integer', 'null'], 'minimum': 1}
_DECIMAL = {'anyOf': [
    {'type': 'number', 'minimum': 0},
    {'type': 'string', 'pattern': r'^(?:0|[1-9]\d*)(?:\.\d+)?$'},
]}
_PATH_PK = _object({'pk': _ID}, ('pk',))
_PATH_INVENTORY = _object({'inventory_id': _ID}, ('inventory_id',))


def _read(route, permission, properties=None, label='查询'):
    return {
        'label': label,
        'route': route,
        'method': 'GET',
        'read': True,
        'permission': permission,
        'input_schema': _page(properties),
        'path_schema': _object(),
    }


def _detail_read(route, permission, label='详情', properties=None):
    spec = _read(route, permission, label=label)
    spec['input_schema'] = _object(properties)
    spec['path_schema'] = _PATH_PK
    return spec


def _post(route, permission, properties=None, required=(), label='提交', path=None,
          target_model=None, target_key=None, encoding='json', method='POST', **extra):
    spec = {
        'label': label,
        'route': route,
        'method': method,
        'read': False,
        'permission': permission,
        'operation': 'delete' if method == 'DELETE' else 'update' if method == 'PUT' or target_key else 'create',
        'input_schema': _object(properties, required),
        'path_schema': path or _object(),
        'encoding': encoding,
    }
    if target_model:
        spec['target_model'] = target_model
    if target_key:
        spec['target_key'] = target_key
    spec.update(extra)
    return spec


_LINE = _object({
    'item': _ID, 'location': _ID, 'batch_number': {'type': 'string'},
    'quantity': {'type': 'number', 'exclusiveMinimum': 0},
    'unit_cost': _DECIMAL,
    'production_date': {'type': 'string'}, 'expiry_date': {'type': 'string'},
    'remark': {'type': 'string'},
}, ('item', 'quantity', 'unit_cost'))


OPERATIONS = {
    # Master data and read-only stock views.
    'inventory.warehouse.list': _read('inventory:api_warehouse_list', 'inventory.view_warehouse', label='仓库列表'),
    'inventory.warehouse.create': _post('inventory:api_warehouse_list', 'inventory.add_warehouse', {
        'name': {'type': 'string'}, 'code': {'type': 'string'}, 'warehouse_type': {'type': 'string'},
        'address': {'type': 'string'}, 'manager': _OPTIONAL_ID, 'phone': {'type': 'string'},
        'email': {'type': 'string'}, 'capacity': _DECIMAL, 'status': {'type': 'integer'},
        'is_default': {'type': 'boolean'}, 'remark': {'type': 'string'},
    }, ('name', 'code', 'warehouse_type', 'status'), '新增仓库', target_model='inventory.Warehouse', result_id='data.id'),
    'inventory.warehouse.detail': _detail_read('inventory:api_warehouse_detail', 'inventory.view_warehouse', '仓库详情'),
    'inventory.warehouse.update': _post('inventory:api_warehouse_detail', 'inventory.change_warehouse', {
        'name': {'type': 'string'}, 'code': {'type': 'string'}, 'warehouse_type': {'type': 'string'},
        'address': {'type': 'string'}, 'manager': _OPTIONAL_ID, 'phone': {'type': 'string'},
        'email': {'type': 'string'}, 'capacity': _DECIMAL, 'status': {'type': 'integer'},
        'is_default': {'type': 'boolean'}, 'remark': {'type': 'string'},
    }, ('name', 'code', 'warehouse_type', 'status'), path=_PATH_PK, label='修改仓库', method='PUT', target_model='inventory.Warehouse', target_key='path.pk'),
    'inventory.warehouse.delete': _post('inventory:api_warehouse_detail', 'inventory.delete_warehouse', {}, path=_PATH_PK, label='删除仓库', method='DELETE', target_model='inventory.Warehouse', target_key='path.pk'),
    'inventory.warehouse.fee_rules': _detail_read('inventory:api_warehouse_fee_rules', 'inventory.view_warehousefeerule', '仓储费用规则', {'start_date': {'type': 'string'}, 'end_date': {'type': 'string'}}),
    'inventory.location.list': _read('inventory:api_location_list', 'inventory.view_warehouselocation', {'warehouse_id': _ID}, label='库位列表'),
    'inventory.location.create': _post('inventory:api_location_list', 'inventory.add_warehouselocation', {'warehouse': _ID, 'parent': _OPTIONAL_ID, 'name': {'type': 'string'}, 'code': {'type': 'string'}, 'location_type': {'type': 'string'}, 'capacity': _DECIMAL, 'status': {'type': 'integer'}, 'sort': {'type': 'integer'}}, ('warehouse', 'name', 'code', 'location_type', 'capacity', 'status', 'sort'), '新增库位', target_model='inventory.WarehouseLocation', result_id='data.id'),
    'inventory.location.detail': _detail_read('inventory:api_location_detail', 'inventory.view_warehouselocation', '库位详情'),
    'inventory.location.update': _post('inventory:api_location_detail', 'inventory.change_warehouselocation', {'warehouse': _ID, 'parent': _OPTIONAL_ID, 'name': {'type': 'string'}, 'code': {'type': 'string'}, 'location_type': {'type': 'string'}, 'capacity': _DECIMAL, 'status': {'type': 'integer'}, 'sort': {'type': 'integer'}}, ('warehouse', 'name', 'code', 'location_type', 'capacity', 'status', 'sort'), method='PUT', path=_PATH_PK, label='修改库位', target_model='inventory.WarehouseLocation', target_key='path.pk'),
    'inventory.location.delete': _post('inventory:api_location_detail', 'inventory.delete_warehouselocation', {}, method='DELETE', path=_PATH_PK, label='删除库位', target_model='inventory.WarehouseLocation', target_key='path.pk'),
    'inventory.category.list': _read('inventory:api_category_list', 'inventory.view_inventorycategory', label='分类列表'),
    'inventory.category.create': _post('inventory:api_category_list', 'inventory.add_inventorycategory', {'name': {'type': 'string'}, 'code': {'type': 'string'}, 'category_type': {'type': 'string'}, 'parent': _OPTIONAL_ID, 'description': {'type': 'string'}, 'status': {'type': 'integer'}, 'sort': {'type': 'integer'}}, ('name', 'code', 'category_type', 'status', 'sort'), '新增分类', target_model='inventory.InventoryCategory', result_id='data.id'),
    'inventory.category.detail': _detail_read('inventory:api_category_detail', 'inventory.view_inventorycategory', '分类详情'),
    'inventory.category.update': _post('inventory:api_category_detail', 'inventory.change_inventorycategory', {'name': {'type': 'string'}, 'code': {'type': 'string'}, 'category_type': {'type': 'string'}, 'parent': _OPTIONAL_ID, 'description': {'type': 'string'}, 'status': {'type': 'integer'}, 'sort': {'type': 'integer'}}, ('name', 'code', 'category_type', 'status', 'sort'), method='PUT', path=_PATH_PK, label='修改分类', target_model='inventory.InventoryCategory', target_key='path.pk'),
    'inventory.category.delete': _post('inventory:api_category_detail', 'inventory.delete_inventorycategory', {}, method='DELETE', path=_PATH_PK, label='删除分类', target_model='inventory.InventoryCategory', target_key='path.pk'),
    'inventory.item.list': _read('inventory:api_item_list', 'inventory.view_inventoryitem', {'code': {'type': 'string'}, 'name': {'type': 'string'}, 'category_id': _ID}, label='物料列表'),
    'inventory.item.create': _post('inventory:api_item_list', 'inventory.add_inventoryitem', {'name': {'type': 'string'}, 'code': {'type': 'string'}, 'category': _ID, 'specification': {'type': 'string'}, 'unit': {'type': 'string'}, 'weight': _DECIMAL, 'length': _DECIMAL, 'width': _DECIMAL, 'height': _DECIMAL, 'volume': _DECIMAL, 'barcode': {'type': 'string'}, 'qr_code': {'type': 'string'}, 'image': {'type': 'string'}, 'standard_cost': _DECIMAL, 'average_cost': _DECIMAL, 'latest_cost': _DECIMAL, 'retail_price': _DECIMAL, 'wholesale_price': _DECIMAL, 'min_stock': _DECIMAL, 'max_stock': _DECIMAL, 'reorder_point': _DECIMAL, 'safety_stock': _DECIMAL, 'shelf_life': {'type': 'integer'}, 'status': {'type': 'integer'}, 'description': {'type': 'string'}}, ('name', 'code', 'category', 'unit', 'weight', 'length', 'width', 'height', 'volume', 'standard_cost', 'average_cost', 'latest_cost', 'retail_price', 'wholesale_price', 'min_stock', 'max_stock', 'reorder_point', 'safety_stock', 'shelf_life', 'status'), '新增物料', target_model='inventory.InventoryItem', result_id='data.id'),
    'inventory.item.detail': _detail_read('inventory:api_item_detail', 'inventory.view_inventoryitem', '物料详情'),
    'inventory.item.update': _post('inventory:api_item_detail', 'inventory.change_inventoryitem', {'name': {'type': 'string'}, 'code': {'type': 'string'}, 'category': _ID, 'specification': {'type': 'string'}, 'unit': {'type': 'string'}, 'weight': _DECIMAL, 'length': _DECIMAL, 'width': _DECIMAL, 'height': _DECIMAL, 'volume': _DECIMAL, 'barcode': {'type': 'string'}, 'qr_code': {'type': 'string'}, 'image': {'type': 'string'}, 'standard_cost': _DECIMAL, 'average_cost': _DECIMAL, 'latest_cost': _DECIMAL, 'retail_price': _DECIMAL, 'wholesale_price': _DECIMAL, 'min_stock': _DECIMAL, 'max_stock': _DECIMAL, 'reorder_point': _DECIMAL, 'safety_stock': _DECIMAL, 'shelf_life': {'type': 'integer'}, 'status': {'type': 'integer'}, 'description': {'type': 'string'}}, ('name', 'code', 'category', 'unit', 'weight', 'length', 'width', 'height', 'volume', 'standard_cost', 'average_cost', 'latest_cost', 'retail_price', 'wholesale_price', 'min_stock', 'max_stock', 'reorder_point', 'safety_stock', 'shelf_life', 'status'), method='PUT', path=_PATH_PK, label='修改物料', target_model='inventory.InventoryItem', target_key='path.pk'),
    'inventory.item.delete': _post('inventory:api_item_detail', 'inventory.delete_inventoryitem', {}, method='DELETE', path=_PATH_PK, label='删除物料', target_model='inventory.InventoryItem', target_key='path.pk'),
    'inventory.inventory.list': _read('inventory:api_inventory_list', 'inventory.view_inventory', {'item_code': {'type': 'string'}, 'item_name': {'type': 'string'}, 'warehouse_id': _ID, 'location_id': _ID, 'category_id': _ID, 'status': {'type': 'integer'}}, '库存列表'),
    'inventory.transaction.list': _read('inventory:api_transaction_list', 'inventory.view_stocktransaction', {'transaction_type': {'type': 'string'}, 'item_code': {'type': 'string'}, 'start_date': {'type': 'string'}, 'end_date': {'type': 'string'}}, '库存流水'),

    # Inbound/outbound workflows.  Creation always starts in pending status;
    # check and execute are separate confirmed operations in the native views.
    'inventory.stock_in.list': _read('inventory:api_stock_in_list', 'inventory.view_stockin', {'status': {'type': 'integer'}, 'stock_in_type': {'type': 'string'}}, '入库单列表'),
    'inventory.stock_in.detail': _detail_read('inventory:api_stock_in_detail', 'inventory.view_stockin', '入库单详情'),
    'inventory.stock_in.create': _post('inventory:api_stock_in_list', 'inventory.add_stockin', {'code': {'type': 'string'}, 'stock_in_type': {'type': 'string'}, 'warehouse': _ID, 'supplier': _ID, 'purchase_order': _ID, 'remark': {'type': 'string'}, 'items': {'type': 'array', 'minItems': 1, 'items': _LINE}}, ('stock_in_type', 'warehouse', 'items'), '创建入库单', target_model='inventory.StockIn', result_id='data.id'),
    'inventory.stock_in.check': _post('inventory:api_stock_in_check', 'inventory.change_stockin', {}, path=_PATH_PK, label='审核入库单', target_model='inventory.StockIn', target_key='path.pk'),
    'inventory.stock_in.execute': _post('inventory:api_stock_in_execute', 'inventory.change_stockin', {}, path=_PATH_PK, label='执行入库', target_model='inventory.StockIn', target_key='path.pk'),
    'inventory.stock_in.cancel': _post('inventory:api_stock_in_cancel', 'inventory.change_stockin', {}, path=_PATH_PK, label='取消入库单', target_model='inventory.StockIn', target_key='path.pk'),
    'inventory.stock_out.list': _read('inventory:api_stock_out_list', 'inventory.view_stockout', {'status': {'type': 'integer'}, 'stock_out_type': {'type': 'string'}}, '出库单列表'),
    'inventory.stock_out.detail': _detail_read('inventory:api_stock_out_detail', 'inventory.view_stockout', '出库单详情'),
    'inventory.stock_out.create': _post('inventory:api_stock_out_list', 'inventory.add_stockout', {'code': {'type': 'string'}, 'stock_out_type': {'type': 'string'}, 'warehouse': _ID, 'customer': _ID, 'sales_order': _ID, 'production_task': _ID, 'remark': {'type': 'string'}, 'items': {'type': 'array', 'minItems': 1, 'items': _object({key: value for key, value in _LINE['properties'].items() if key not in {'production_date', 'expiry_date'}}, ('item', 'quantity', 'unit_cost'))}}, ('stock_out_type', 'warehouse', 'items'), '创建出库单', target_model='inventory.StockOut', result_id='data.id'),
    'inventory.stock_out.check': _post('inventory:api_stock_out_check', 'inventory.change_stockout', {}, path=_PATH_PK, label='审核出库单', target_model='inventory.StockOut', target_key='path.pk'),
    'inventory.stock_out.execute': _post('inventory:api_stock_out_execute', 'inventory.change_stockout', {}, path=_PATH_PK, label='执行出库', target_model='inventory.StockOut', target_key='path.pk'),
    'inventory.stock_out.cancel': _post('inventory:api_stock_out_cancel', 'inventory.change_stockout', {}, path=_PATH_PK, label='取消出库单', target_model='inventory.StockOut', target_key='path.pk'),

    # Other native inventory workflows are intentionally exposed as explicit,
    # confirmable operations. Their detailed business validation remains in the
    # existing view/service implementation.
    'inventory.transfer.list': _read('inventory:api_transfer_list', 'inventory.view_stocktransfer', {'status': {'type': 'integer'}}, label='调拨列表'),
    'inventory.transfer.detail': _detail_read('inventory:api_transfer_detail', 'inventory.view_stocktransfer', '调拨详情'),
    'inventory.transfer.create': _post('inventory:api_transfer_list', 'inventory.add_stocktransfer', {'from_warehouse_id': _ID, 'to_warehouse_id': _ID, 'items': {'type': 'array', 'minItems': 1, 'items': _object({'item_id': _ID, 'quantity': {'type': 'number', 'exclusiveMinimum': 0}, 'from_location_id': _ID, 'to_location_id': _ID, 'batch_number': {'type': 'string'}, 'unit_cost': _DECIMAL, 'remark': {'type': 'string'}}, ('item_id', 'quantity'))}, 'code': {'type': 'string'}, 'remark': {'type': 'string'}}, ('from_warehouse_id', 'to_warehouse_id', 'items'), '创建调拨单', target_model='inventory.StockTransfer', result_id='data.id'),
    'inventory.transfer.check': _post('inventory:api_transfer_check', 'inventory.change_stocktransfer', {}, path=_PATH_PK, label='审核调拨单', target_model='inventory.StockTransfer', target_key='path.pk'),
    'inventory.transfer.execute': _post('inventory:api_transfer_execute', 'inventory.change_stocktransfer', {}, path=_PATH_PK, label='执行调拨', target_model='inventory.StockTransfer', target_key='path.pk'),
    'inventory.transfer.cancel': _post('inventory:api_transfer_cancel', 'inventory.change_stocktransfer', {}, path=_PATH_PK, label='取消调拨单', target_model='inventory.StockTransfer', target_key='path.pk'),
    'inventory.check.list': _read('inventory:api_check_list', 'inventory.view_stockcheck', {'status': {'type': 'integer'}, 'check_type': {'type': 'string'}}, label='盘点列表'),
    'inventory.check.detail': _detail_read('inventory:api_check_detail', 'inventory.view_stockcheck', '盘点详情'),
    'inventory.check.create': _post('inventory:api_check_list', 'inventory.add_stockcheck', {'warehouse_id': _ID, 'items': {'type': 'array', 'minItems': 1, 'items': _object({'item_id': _ID, 'actual_quantity': {'type': 'number', 'minimum': 0}, 'location_id': _ID, 'batch_number': {'type': 'string'}, 'unit_cost': _DECIMAL, 'remark': {'type': 'string'}}, ('item_id', 'actual_quantity'))}, 'code': {'type': 'string'}, 'check_type': {'type': 'string'}, 'category_id': _ID, 'remark': {'type': 'string'}}, ('warehouse_id', 'items'), '创建盘点单', target_model='inventory.StockCheck', result_id='data.id'),
    'inventory.check.submit': _post('inventory:api_check_submit', 'inventory.change_stockcheck', {}, path=_PATH_PK, label='提交盘点', target_model='inventory.StockCheck', target_key='path.pk'),
    'inventory.check.approve': _post('inventory:api_check_approve', 'inventory.change_stockcheck', {}, path=_PATH_PK, label='审批盘点', target_model='inventory.StockCheck', target_key='path.pk'),
    'inventory.alert.list': _read('inventory:api_alert_list', 'inventory.view_inventoryalert', {'alert_type': {'type': 'string'}, 'status': {'type': 'integer'}}, '库存预警'),
    'inventory.alert.handle': _post('inventory:api_alert_handle', 'inventory.change_inventoryalert', {'remark': {'type': 'string'}}, path=_PATH_PK, label='处理库存预警', target_model='inventory.InventoryAlert', target_key='path.pk'),
    'inventory.alert.refresh_expiring': _post('inventory:api_alert_refresh_expiring', 'inventory.change_inventoryalert', {'days': {'type': 'integer', 'minimum': 0, 'maximum': 3650}}, label='刷新效期预警'),
    'inventory.cost_adjustment.list': _read('inventory:api_cost_adjustment_list', 'inventory.view_inventorycostadjustment', label='成本调整列表'),
    'inventory.cost_adjustment.create': _post('inventory:api_cost_adjustment_list', 'inventory.add_inventorycostadjustment', {'inventory_id': _ID, 'new_unit_cost': _DECIMAL, 'remark': {'type': 'string'}}, ('inventory_id', 'new_unit_cost'), '提交成本调整', target_model='inventory.InventoryCostAdjustment', result_id='data.id'),
    'inventory.cost_adjustment.approve': _post('inventory:api_cost_adjustment_approve', 'inventory.change_inventorycostadjustment', {}, path=_PATH_PK, label='审批成本调整', target_model='inventory.InventoryCostAdjustment', target_key='path.pk'),
    'inventory.accounting_profile.get': _read('inventory:api_accounting_profile', 'inventory.view_inventoryaccountingprofile', label='库存会计配置'),
    'inventory.accounting_profile.update': _post('inventory:api_accounting_profile', 'inventory.change_inventoryaccountingprofile', {'inventory_account_id': _ID, 'purchase_clearing_account_id': _ID, 'cost_of_sales_account_id': _ID, 'cost_variance_account_id': _ID, 'is_active': {'type': 'boolean'}}, ('inventory_account_id', 'purchase_clearing_account_id', 'cost_of_sales_account_id', 'cost_variance_account_id'), '更新库存会计配置', target_model='inventory.InventoryAccountingProfile'),
    'inventory.report.summary': _read('inventory:api_report_summary', 'inventory.view_inventory', {'warehouse_id': _ID, 'category_id': _ID}, '库存汇总报表'),
    'inventory.report.transaction': _read('inventory:api_report_transaction', 'inventory.view_stocktransaction', {'start_date': {'type': 'string'}, 'end_date': {'type': 'string'}, 'transaction_type': {'type': 'string'}}, '库存变动报表'),
    'inventory.report.valuation': _read('inventory:api_report_valuation', 'inventory.view_inventory', {'warehouse_id': _ID}, '库存估值报表'),
    'inventory.ai.forecast': {
        'label': '库存需求预测', 'route': 'inventory:ai_inventory_forecast', 'method': 'GET', 'read': True,
        'permission': 'inventory.view_inventory', 'input_schema': _object(),
        'path_schema': _PATH_INVENTORY,
    },
}


# File transfer needs an attachment transport before these routes can be exposed.
UNSUPPORTED_OPERATIONS = {
    'inventory.delivery_note_fee.import': {
        'route': 'inventory:api_delivery_note_fee_import',
        'method': 'POST',
        'reason': '送货费用导入需要 XLSX 附件传输',
    },
    'inventory.delivery_note.receipt': {
        'route': 'inventory:api_fulfillment_delivery_note_receipt',
        'method': 'POST',
        'reason': '收货确认需要 PDF 或图片附件传输',
    },
    'inventory.logistics_charge.export': {
        'route': 'inventory:api_logistics_charge_export',
        'method': 'GET',
        'reason': '物流费用导出需要 CSV 下载传输',
    },
}


_ORDER_LINE = _object({
    'item_id': _ID, 'quantity': {'type': 'number', 'exclusiveMinimum': 0},
    'unit_price': _DECIMAL, 'unit_cost': _DECIMAL, 'tax_rate': _DECIMAL,
    'tax_amount': _DECIMAL, 'discount_rate': _DECIMAL, 'batch_number': {'type': 'string'},
    'expected_date': {'type': 'string'}, 'remark': {'type': 'string'},
}, ('item_id', 'quantity'))
_PURCHASE_FIELDS = {
    'code': {'type': 'string'}, 'order_type': {'type': 'string'}, 'trade_term': {'type': 'string'},
    'supplier_id': _ID, 'warehouse_id': _ID, 'order_date': {'type': 'string'},
    'payment_due_date': {'type': 'string'}, 'expected_date': {'type': 'string'},
    'contact_person': {'type': 'string'}, 'contact_phone': {'type': 'string'},
    'delivery_address': {'type': 'string'}, 'payment_terms': {'type': 'string'},
    'remark': {'type': 'string'}, 'items': {'type': 'array', 'minItems': 1, 'items': _object({
        key: value for key, value in _ORDER_LINE['properties'].items()
        if key not in {'unit_cost', 'discount_rate', 'batch_number'}
    }, ('item_id', 'quantity'))},
}
_SALES_FIELDS = {
    'code': {'type': 'string'}, 'order_type': {'type': 'string'}, 'trade_term': {'type': 'string'},
    'customer_id': _ID, 'warehouse_id': _ID, 'contract_id': _ID,
    'order_date': {'type': 'string'}, 'expected_date': {'type': 'string'},
    'contact_person': {'type': 'string'}, 'contact_phone': {'type': 'string'},
    'shipping_address': {'type': 'string'}, 'payment_terms': {'type': 'string'},
    'discount_amount': _DECIMAL, 'tax_amount': _DECIMAL,
    'remark': {'type': 'string'}, 'items': {'type': 'array', 'minItems': 1, 'items': _ORDER_LINE},
}
OPERATIONS.update({
    'inventory.purchase.list': _read('inventory:api_purchase_list', 'inventory.view_purchaseorder', {'status': {'type': 'integer'}}, '采购订单列表'),
    'inventory.purchase.detail': _detail_read('inventory:api_purchase_detail', 'inventory.view_purchaseorder', '采购订单详情'),
    'inventory.purchase.create': _post('inventory:api_purchase_list', 'inventory.add_purchaseorder', _PURCHASE_FIELDS, ('supplier_id', 'items'), '创建采购订单', target_model='inventory.PurchaseOrder', result_id='data.id'),
    'inventory.purchase.receive': _post('inventory:api_purchase_check', 'inventory.change_purchaseorder', {'items': {'type': 'array', 'items': _object({'purchase_order_item_id': _ID, 'quantity': {'type': 'number', 'exclusiveMinimum': 0}, 'unit_cost': _DECIMAL, 'batch_number': {'type': 'string'}, 'location_id': _ID, 'production_date': {'type': 'string'}, 'expiry_date': {'type': 'string'}}, ('purchase_order_item_id', 'quantity'))}}, path=_PATH_PK, label='采购收货并生成入库单', target_model='inventory.PurchaseOrder', target_key='path.pk'),
    'inventory.purchase.return': _post('inventory:api_purchase_return', 'inventory.add_stockout', {'stock_in_id': _ID, 'items': {'type': 'array', 'minItems': 1, 'items': _object({'stock_in_item_id': _ID, 'quantity': {'type': 'number', 'exclusiveMinimum': 0}, 'location_id': _ID, 'remark': {'type': 'string'}}, ('stock_in_item_id', 'quantity'))}, 'remark': {'type': 'string'}}, ('stock_in_id', 'items'), '创建采购退货', target_model='inventory.StockOut', result_id='data.stock_out_id'),
    'inventory.sales.list': _read('inventory:api_sales_list', 'inventory.view_salesorder', {'status': {'type': 'integer'}}, '销售订单列表'),
    'inventory.sales.detail': _detail_read('inventory:api_sales_detail', 'inventory.view_salesorder', '销售订单详情'),
    'inventory.sales.trace': _detail_read('inventory:api_sales_trace', 'inventory.view_salesorder', '销售订单履约追踪'),
    'inventory.sales.create': _post('inventory:api_sales_list', 'inventory.add_salesorder', _SALES_FIELDS, ('customer_id', 'items'), '创建销售订单', target_model='inventory.SalesOrder', result_id='data.id'),
    'inventory.sales.ship': _post('inventory:api_sales_check', 'inventory.change_salesorder', {'items': {'type': 'array', 'items': _object({'sales_order_item_id': _ID, 'quantity': {'type': 'number', 'exclusiveMinimum': 0}, 'batch_number': {'type': 'string'}, 'location_id': _ID}, ('sales_order_item_id', 'quantity'))}}, path=_PATH_PK, label='销售发货并预占库存', target_model='inventory.SalesOrder', target_key='path.pk'),
    'inventory.sales.return': _post('inventory:api_sales_return', 'inventory.add_stockin', {'stock_out_id': _ID, 'items': {'type': 'array', 'minItems': 1, 'items': _object({'stock_out_item_id': _ID, 'quantity': {'type': 'number', 'exclusiveMinimum': 0}, 'location_id': _ID, 'remark': {'type': 'string'}}, ('stock_out_item_id', 'quantity'))}, 'remark': {'type': 'string'}}, ('stock_out_id', 'items'), '创建销售退货', target_model='inventory.StockIn', result_id='data.stock_in_id'),
    'inventory.shipment.status': _post('inventory:api_shipment_status', 'inventory.change_shipment', {'status': {'type': 'string', 'enum': ['planned', 'in_transit', 'arrived', 'released', 'delivered', 'exception', 'cancelled']}, 'transport_status': {'type': 'string', 'minLength': 1}, 'customs_status': {'type': 'string', 'enum': ['not_required', 'pending', 'cleared', 'exception']}, 'document_status': {'type': 'string', 'enum': ['pending', 'partial', 'complete']}, 'next_action': {'type': 'string'}}, path=_PATH_PK, label='更新运输状态', target_model='inventory.Shipment', target_key='path.pk'),
    'inventory.fulfillment.allocation': _post('inventory:api_fulfillment_allocation', 'inventory.add_cargoallocation', {'sales_order_item_id': _ID, 'stock_in_item_id': _ID, 'quantity': {'type': 'number', 'exclusiveMinimum': 0}, 'note': {'type': 'string'}}, ('sales_order_item_id', 'stock_in_item_id', 'quantity'), '货物配货', target_model='inventory.CargoAllocation', result_id='data.id'),
    'inventory.fulfillment.purchase_flow': _post('inventory:api_fulfillment_purchase_flow', 'inventory.add_purchaseflowrecord', {'purchase_order_item_id': _ID, 'flow_type': {'type': 'string', 'enum': ['delivery', 'loss_normal', 'loss_abnormal', 'sample', 'return']}, 'quantity': {'type': 'number', 'exclusiveMinimum': 0}, 'return_stock_out_id': _ID, 'receiver': {'type': 'string'}, 'purpose': {'type': 'string'}, 'remark': {'type': 'string'}}, ('purchase_order_item_id', 'flow_type', 'quantity'), '记录采购流向', target_model='inventory.PurchaseFlowRecord', result_id='data.id'),
    'inventory.fulfillment.shipment': _post('inventory:api_fulfillment_shipment', 'inventory.add_shipment', {'sales_order_id': _ID, 'code': {'type': 'string'}, 'items': {'type': 'array', 'minItems': 1, 'items': _object({'allocation_id': _ID, 'quantity': {'type': 'number', 'exclusiveMinimum': 0}}, ('allocation_id', 'quantity'))}, 'origin': {'type': 'string'}, 'destination': {'type': 'string'}, 'tracking_no': {'type': 'string'}, 'etd': {'type': 'string'}, 'eta': {'type': 'string'}, 'next_action': {'type': 'string'}, 'remark': {'type': 'string'}}, ('sales_order_id', 'code', 'items'), '创建运输任务', target_model='inventory.Shipment', result_id='data.id'),
    'inventory.fulfillment.delivery_note': _post('inventory:api_fulfillment_delivery_note', 'inventory.add_deliverynote', {'sales_order_id': _ID, 'code': {'type': 'string'}, 'items': {'type': 'array', 'minItems': 1, 'items': _object({'allocation_id': _ID, 'quantity': {'type': 'number', 'exclusiveMinimum': 0}}, ('allocation_id', 'quantity'))}, 'delivery_date': {'type': 'string'}, 'remark': {'type': 'string'}}, ('sales_order_id', 'code', 'items'), '创建送货单', target_model='inventory.DeliveryNote', result_id='data.id'),
    'inventory.fulfillment.transport_fee': _post('inventory:api_fulfillment_transport_fee', 'inventory.add_transportfee', {'code': {'type': 'string'}, 'amount': {'type': 'number', 'minimum': 0}, 'currency': {'type': 'string'}, 'route': {'type': 'string'}, 'source_reference': {'type': 'string'}, 'remark': {'type': 'string'}, 'shipment_id': _ID, 'delivery_note_ids': {'type': 'array', 'minItems': 1, 'items': _ID}, 'manual_amounts': {'type': 'object'}}, ('code', 'amount', 'delivery_note_ids'), '登记运输费用', target_model='inventory.TransportFee', result_id='data.id'),
    'inventory.logistics_charge.create': _post('inventory:api_fulfillment_logistics_charge', 'inventory.add_logisticschargebill', {'warehouse_id': _ID, 'fee_type': {'type': 'string'}, 'period_start': {'type': 'string'}, 'period_end': {'type': 'string'}, 'quantity': _DECIMAL, 'customer_id': _ID, 'sales_order_id': _ID, 'delivery_note_id': _ID}, ('warehouse_id', 'fee_type', 'period_start', 'period_end'), '生成物流费用账单', target_model='inventory.LogisticsChargeBill', result_id='data.id'),
    'inventory.logistics_charge.list': _read('inventory:api_logistics_charge_list', 'inventory.view_logisticschargebill', {'warehouse_id': _ID, 'customer_id': _ID, 'sales_order_id': _ID, 'delivery_note_id': _ID, 'customer': {'type': 'string'}, 'sales_order': {'type': 'string'}, 'delivery_note': {'type': 'string'}, 'fee_type': {'type': 'string'}, 'status': {'type': 'string'}, 'start_date': {'type': 'string'}, 'end_date': {'type': 'string'}}, '物流费用账单'),
    'inventory.delivery_note_fee.list': _read('inventory:api_delivery_note_fee_list', 'inventory.view_deliverynotefee', {'status': {'type': 'string'}}, '送货费用列表'),
    'inventory.delivery_note_fee.confirm': _post('inventory:api_delivery_note_fee_confirm', 'inventory.change_deliverynotefee', {'delivery_note_id': _ID, 'delivery_note_code': {'type': 'string'}, 'fee_type': {'type': 'string'}, 'amount': _DECIMAL}, path=_PATH_PK, label='确认送货费用', target_model='inventory.DeliveryNoteFee', target_key='path.pk'),
    'inventory.framework_settlement.create': _post('inventory:api_fulfillment_framework_settlement', 'inventory.add_frameworksettlement', {'purchase_order_id': _ID, 'settlement_date': {'type': 'string'}, 'actual_quantity': {'type': 'number', 'exclusiveMinimum': 0}, 'payment_amount': _DECIMAL, 'market_unit_price': _DECIMAL}, ('purchase_order_id', 'settlement_date', 'actual_quantity', 'payment_amount', 'market_unit_price'), '提交框架采购结算', target_model='inventory.FrameworkSettlement', result_id='data.id'),
    'inventory.framework_settlement.approve': _post('inventory:api_fulfillment_framework_settlement_approve', 'inventory.change_frameworksettlement', {}, path=_PATH_PK, label='审批框架结算', target_model='inventory.FrameworkSettlement', target_key='path.pk'),
    'inventory.repurchase.create': _post('inventory:api_fulfillment_repurchase', 'inventory.add_cargorepurchase', {'sales_order_id': _ID, 'item_id': _ID, 'quantity': {'type': 'number', 'exclusiveMinimum': 0}, 'repurchase_unit_price': _DECIMAL, 'remark': {'type': 'string'}}, ('sales_order_id', 'item_id', 'quantity', 'repurchase_unit_price'), '登记货物回购', target_model='inventory.CargoRepurchase', result_id='data.id'),
    'inventory.deposit.release': _post('inventory:api_fulfillment_deposit_release', 'inventory.change_contractdeposit', {'execution_ratio': {'type': 'number', 'minimum': 0, 'maximum': 1}}, path=_PATH_PK, label='释放合同保证金', target_model='inventory.ContractDeposit', target_key='path.pk'),
    'inventory.quality_claim.create': _post('inventory:api_fulfillment_quality_claim', 'inventory.add_qualityclaim', {'code': {'type': 'string'}, 'purchase_order_id': _ID, 'sales_order_id': _ID, 'item_id': _ID, 'claim_type': {'type': 'string'}, 'quantity': _DECIMAL, 'amount': _DECIMAL, 'description': {'type': 'string'}}, ('item_id', 'claim_type', 'description'), '登记质量索赔', target_model='inventory.QualityClaim', result_id='data.id'),
    'inventory.quality_claim.settle': _post('inventory:api_fulfillment_quality_claim_settle', 'inventory.change_qualityclaim', {}, path=_PATH_PK, label='结算质量索赔', target_model='inventory.QualityClaim', target_key='path.pk'),
    'inventory.cargo_loan.create': _post('inventory:api_fulfillment_cargo_loan', 'inventory.add_cargoloan', {'code': {'type': 'string'}, 'item_id': _ID, 'sales_order_id': _ID, 'borrower': {'type': 'string'}, 'quantity': {'type': 'number', 'exclusiveMinimum': 0}, 'due_date': {'type': 'string'}, 'remark': {'type': 'string'}}, ('item_id', 'borrower', 'quantity', 'due_date'), '登记借货', target_model='inventory.CargoLoan', result_id='data.id'),
    'inventory.cargo_loan.return': _post('inventory:api_fulfillment_cargo_loan_return', 'inventory.change_cargoloan', {'returned_quantity': {'type': 'number', 'exclusiveMinimum': 0}}, path=_PATH_PK, label='登记借货归还', target_model='inventory.CargoLoan', target_key='path.pk'),
    'inventory.insurance.complete': _post('inventory:api_fulfillment_insurance_complete', 'inventory.change_cargoinsurancetask', {'policy_reference': {'type': 'string', 'minLength': 1}}, ('policy_reference',), path=_PATH_PK, label='确认货运保险', target_model='inventory.CargoInsuranceTask', target_key='path.pk'),
})

for _kind, _form_class in (
    ('warehouse', WarehouseForm), ('location', WarehouseLocationForm),
    ('category', InventoryCategoryForm), ('item', InventoryItemForm),
):
    OPERATIONS[f'inventory.{_kind}.update']['form_class'] = _form_class
    OPERATIONS[f'inventory.{_kind}.update']['input_schema']['required'] = []
