"""Customer read operations backed by the CRM visibility policy."""

from apps.ai.services.native_workflows import ID, obj


OPERATIONS = {
    'customer.detail': {
        'name': 'customer.detail',
        'label': '查询客户详情',
        'route': 'customer:customer_detail_api',
        'permission': 'customer.view_customer',
        'method': 'GET',
        'read': True,
        'encoding': 'json',
        'schema': obj(),
        'params': obj({'pk': ID}, ['pk']),
    },
}
