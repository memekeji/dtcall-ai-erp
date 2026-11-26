"""Permission-scoped reads from the existing message APIs."""


def obj(properties=None, required=()):
    return {
        'type': 'object',
        'properties': properties or {},
        'required': list(required),
        'additionalProperties': False,
    }


ID = {'type': 'integer', 'minimum': 1}
PAGE = {
    'page': ID,
    'page_size': {'type': 'integer', 'minimum': 1, 'maximum': 100},
}


def read(route, permission, label, fields=None, *, path=None):
    return {
        'route': route,
        'permission': permission,
        'label': label,
        'method': 'GET',
        'read': True,
        'encoding': 'json',
        'input_schema': obj(fields),
        'path_schema': obj({path: ID}, [path]) if path else obj(),
    }


OPERATIONS = {
    'message.list': read(
        'message:message-list', 'message.view_message', '查询当前用户消息', {
            **PAGE,
            'category_type': {'type': 'string', 'maxLength': 30},
            'is_read': {'type': 'string', 'enum': ['true', 'false']},
            'is_starred': {'type': 'string', 'enum': ['true', 'false']},
            'search': {'type': 'string', 'maxLength': 200},
            'ordering': {'type': 'string', 'enum': ['created_at', '-created_at', 'priority', '-priority']},
        }),
    'message.category.list': read(
        'message:message-category-list', 'message.view_message', '查询消息分类', PAGE),
    'message.stats': read(
        'message:message-stats', 'message.view_message_stats', '查询当前用户消息统计'),
    'message.unread_count': read(
        'message:unread-count', 'message.view_message', '查询当前用户未读消息数'),
    'message.conversation.list': read(
        'message:conversation-list', 'message.view_conversation_center', '查询当前用户会话', {
            **PAGE,
            'conversation_type': {'type': 'string', 'enum': ['direct', 'group', 'department', 'system']},
            'search': {'type': 'string', 'maxLength': 200},
            'ordering': {'type': 'string', 'enum': ['last_message_at', '-last_message_at', 'created_at', '-created_at']},
        }),
    'message.conversation.messages': read(
        'message:conversation-messages', 'message.view_conversation_center', '查询会话消息', PAGE, path='pk'),
}


__all__ = ['OPERATIONS']
