"""Permission-scoped reads from the marketing workbench APIs."""


def obj(properties=None, required=()):
    return {
        'type': 'object',
        'properties': properties or {},
        'required': list(required),
        'additionalProperties': False,
    }


OPERATIONS = {
    'marketing.dashboard': {
        'route': 'marketing:dashboard_data',
        'permission': 'marketing.view_marketingcampaign',
        'label': '查询营销工作台概览',
        'method': 'GET',
        'read': True,
        'encoding': 'json',
        'input_schema': obj(),
        'path_schema': obj(),
    },
    'marketing.credentials': {
        'route': 'marketing:credential_list',
        'permission': 'marketing.view_channelcredential',
        'label': '查询已脱敏营销渠道配置',
        'method': 'GET',
        'read': True,
        'encoding': 'json',
        'input_schema': obj(),
        'path_schema': obj(),
    },
    'marketing.campaigns': {
        'route': 'marketing:campaign_list',
        'permission': 'marketing.view_marketingcampaign',
        'label': '查询营销活动',
        'method': 'GET',
        'read': True,
        'encoding': 'json',
        'input_schema': obj(),
        'path_schema': obj(),
    },
}


__all__ = ['OPERATIONS']
