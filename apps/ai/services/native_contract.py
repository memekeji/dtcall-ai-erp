"""Read-only contract and contract master-data MCP operations."""


def _object(properties=None):
    return {
        'type': 'object',
        'properties': properties or {},
        'additionalProperties': False,
    }


ID = {'type': 'integer', 'minimum': 1}
TEXT = {'type': 'string', 'maxLength': 200}
PAGE = {
    'page': {'type': 'integer', 'minimum': 1, 'maximum': 100000},
    'limit': {'type': 'integer', 'minimum': 1, 'maximum': 100},
}
SEARCH = {**PAGE, 'search': TEXT, 'keywords': TEXT}
CONTRACT_FILTERS = {
    **PAGE,
    'code': TEXT,
    'status': TEXT,
    'check_status': TEXT,
    'customer': TEXT,
    'keywords': TEXT,
    'tab': {'type': 'string', 'enum': ['0', '1', '2', '3', '4']},
}
PURCHASE_FILTERS = {
    **PAGE,
    'code': TEXT,
    'status': TEXT,
    'check_status': TEXT,
    'keywords': TEXT,
    'project_id': ID,
    'tab': {'type': 'string', 'enum': ['0', '1', '2', '3', '4']},
    'sign_date': TEXT,
    'date': TEXT,
}


def _read(route, permission, properties, label):
    return {
        'label': label,
        'route': route,
        'method': 'GET',
        'read': True,
        'permission': permission,
        'input_schema': _object(properties),
        'path_schema': _object(),
    }


OPERATIONS = {
    'contract.product.list': _read(
        'contract:product_datalist', 'contract.view_product',
        {**SEARCH, 'category_id': ID, 'order_field': TEXT}, '查询产品'),
    'contract.service.list': _read(
        'contract:contract_services_datalist', 'contract.view_service',
        SEARCH, '查询服务'),
    'contract.category.list': _read(
        'contract:contract_category_datalist', 'contract.view_contract_category',
        SEARCH, '查询合同分类'),
    'contract.category.children': _read(
        'contract:contract_category_children', 'contract.view_contract_category',
        {}, '查询合同分类树'),
    'contract.category.children_by_parent': {
        **_read('contract:contract_category_children_by_parent',
                'contract.view_contract_category', PAGE, '查询下级合同分类'),
        'path_schema': _object({'parent_id': ID}),
    },
    'contract.product_category.list': _read(
        'contract:product_category_datalist', 'contract.view_product',
        SEARCH, '查询产品分类'),
    'contract.service_category.list': _read(
        'contract:service_category_datalist', 'contract.view_service',
        SEARCH, '查询服务分类'),
    'contract.supplier.list': _read(
        'contract:supplier_datalist', 'contract.view_supplier',
        SEARCH, '查询供应商'),
    'contract.purchase_category.list': _read(
        'contract:purchase_category_datalist', 'contract.view_purchase_category',
        SEARCH, '查询采购分类'),
    'contract.purchase_item.list': _read(
        'contract:purchase_item_datalist', 'contract.view_purchase_item',
        SEARCH, '查询采购项目'),
    'contract.sales.list': _read(
        'contract:contract_sales_datalist', 'contract.view_contract',
        CONTRACT_FILTERS, '查询销售合同'),
    'contract.purchase.list': _read(
        'contract:contract_purchase_datalist', 'contract.view_contract',
        PURCHASE_FILTERS, '查询采购合同'),
    'contract.archive.list': _read(
        'contract:contract_archive_datalist', 'contract.view_contract_archive',
        CONTRACT_FILTERS, '查询已归档合同'),
    'contract.terminate.list': _read(
        'contract:contract_terminate_datalist', 'contract.view_contract',
        CONTRACT_FILTERS, '查询已终止合同'),
    'contract.cancel.list': _read(
        'contract:contract_cancel_datalist', 'contract.view_contract',
        CONTRACT_FILTERS, '查询已作废合同'),
}


__all__ = ['OPERATIONS']
