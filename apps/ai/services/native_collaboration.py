"""Project and disk operations backed by the logged-in native controllers."""

from functools import partial

from django.db.models import Q

from apps.disk.models import DiskFile, DiskFolder, DiskShare
from apps.project.models import Project


def obj(properties=None, required=()):
    return {'type': 'object', 'properties': properties or {}, 'required': list(required), 'additionalProperties': False}


ID = {'type': 'integer', 'minimum': 1}
OPTIONAL_ID = {'type': ['integer', 'null'], 'minimum': 1}
PAGE = {'page': ID, 'limit': {'type': 'integer', 'minimum': 1, 'maximum': 100}}
NAME = {'type': 'string', 'minLength': 1, 'maxLength': 200}
FLAG = {'type': 'string', 'enum': ['on', 'off']}


def editable_projects(user):
    queryset = Project.objects.filter(delete_time__isnull=True)
    return queryset if user.is_superuser else queryset.filter(Q(creator=user) | Q(manager=user)).distinct()


def owned_items(model, user):
    return model.objects.filter(**{'creator' if model is DiskShare else 'owner': user})


def operation(route, permission, label, fields=None, required=(), *, read=False, key=None,
              model=None, scope=None, body_key=None, result_id=None, **extra):
    item = {'route': route, 'permission': 'user.' + permission, 'label': label,
            'method': 'GET' if read else 'POST', 'read': read, 'encoding': 'form',
            'input_schema': obj(fields, required), 'path_schema': obj({key: ID}, (key,)) if key else obj()}
    if model:
        item.update(target_model=model._meta.label, operation='create' if not (key or body_key) else 'update')
    if key or body_key:
        item['target_key'] = ('path.' + key) if key else ('data.' + body_key)
    if scope:
        item['queryset'] = scope
    if result_id:
        item['result_id'] = result_id
    return {**item, **extra}


PROJECT_FIELDS = {
    'name': {'type': 'string', 'minLength': 1, 'maxLength': 255},
    'code': {'type': 'string', 'minLength': 1, 'maxLength': 100},
    'description': {'type': 'string'}, 'category_id': OPTIONAL_ID, 'manager_id': OPTIONAL_ID,
    'customer_id': ID, 'contract_id': OPTIONAL_ID,
    'start_date': {'type': 'string', 'format': 'date'}, 'end_date': {'type': 'string', 'format': 'date'},
    'budget': {'type': 'number', 'minimum': 0}, 'priority': {'type': 'integer', 'enum': [1, 2, 3, 4]},
    'member_ids': {'type': 'array', 'items': ID, 'uniqueItems': True},
}
SHARE_FIELDS = {
    'type': {'type': 'string', 'enum': ['file', 'folder']}, 'id': ID,
    'expire_days': {'type': 'integer', 'minimum': 0, 'maximum': 365},
    'permission_type': {'type': 'string', 'enum': ['view', 'download', 'edit']},
    'allow_download': FLAG, 'allow_preview': FLAG, 'allow_copy': FLAG, 'allow_screenshot': FLAG,
    'access_limit': {'type': 'integer', 'minimum': 0}, 'download_limit': {'type': 'integer', 'minimum': 0},
    'is_active': FLAG,
}

OPERATIONS = {
    'project.list': operation('project:project_list', 'view_project', '查询可见项目',
        {**PAGE, 'keywords': {'type': 'string'}, 'status': {'type': 'integer', 'enum': [0, 1, 2, 3, 4, 5]},
         'category_id': ID, 'manager_id': ID, 'customer_id': ID}, read=True),
    'project.detail': operation('project:project_detail', 'view_project_detail', '查询项目详情', read=True, key='project_id'),
    'project.create': operation('project:project_add', 'add_project', '创建项目及主任务', PROJECT_FIELDS,
        ('name', 'code', 'customer_id', 'start_date', 'end_date'), model=Project, result_id='data.id'),
    'project.update': operation('project:project_edit', 'change_project', '编辑项目',
        {**PROJECT_FIELDS, 'status': {'type': 'integer', 'enum': [0, 1, 2, 3, 4, 5]},
         'progress': {'type': 'integer', 'minimum': 0, 'maximum': 100}, 'actual_cost': {'type': 'number', 'minimum': 0}},
        key='project_id', model=Project, scope=editable_projects),
    'project.delete': operation('project:project_delete', 'delete_project', '删除项目',
        key='project_id', model=Project, scope=editable_projects, operation='delete'),
    'project.category.list': operation('project:project_category_list', 'view_project_category', '查询项目分类',
        {**PAGE, 'keywords': {'type': 'string'}}, read=True),
    'disk.personal.list': operation('disk:personal', 'view_disk', '查询个人网盘',
        {**PAGE, 'folder_id': ID, 'search': {'type': 'string'}}, read=True),
    'disk.shared.list': operation('disk:shared', 'view_disk', '查询可见内部共享', {**PAGE, 'folder_id': ID}, read=True),
    'disk.recycle.list': operation('disk:recycle', 'view_disk', '查询个人回收站', PAGE, read=True),
    'disk.search': operation('disk:file_search', 'view_disk', '搜索个人网盘',
        {'q': {'type': 'string', 'minLength': 1}, 'type': {'type': 'string', 'enum': [value for value, _ in DiskFile.FILE_TYPES]}}, ('q',), read=True),
    'disk.folder.create': operation('disk:folder_create', 'add_disk_folder', '创建网盘文件夹',
        {'name': NAME, 'parent_id': OPTIONAL_ID}, ('name',), model=DiskFolder, result_id='data.id'),
    'disk.share.list': operation('disk:share_create', 'view_disk', '查询自己的外链分享设置',
        {**PAGE, 'type': SHARE_FIELDS['type'], 'id': ID}, ('type', 'id'), read=True),
    'disk.share.create': operation('disk:share_create', 'change_disk_file', '创建公开外链分享',
        SHARE_FIELDS, tuple(SHARE_FIELDS), model=DiskShare, result_id='data.share_id', external=True),
    'disk.share.update': operation('disk:share_create', 'change_disk_file', '更新外链分享设置',
        {**SHARE_FIELDS, 'share_id': ID, 'keep_password': {'type': 'string', 'enum': ['1']}},
        (*SHARE_FIELDS, 'share_id', 'keep_password'), model=DiskShare, body_key='share_id',
        scope=partial(owned_items, DiskShare), external=True),
    'disk.share.manage': operation('disk:share_manage', 'change_disk_file', '启用、停用或删除自己的外链分享',
        {'share_id': ID, 'action': {'type': 'string', 'enum': ['enable', 'disable', 'delete']}}, ('share_id', 'action'),
        model=DiskShare, body_key='share_id', scope=partial(owned_items, DiskShare), external=True),
}
OPERATIONS['project.list'].update(method='GET', read=True, encoding='json')
OPERATIONS['project.detail'].update(method='GET', read=True, encoding='json')
OPERATIONS['project.category.list'].update(method='GET', read=True, encoding='json')
OPERATIONS['disk.personal.list'].update(method='GET', read=True, encoding='json')
OPERATIONS['disk.shared.list'].update(method='GET', read=True, encoding='json')
OPERATIONS['disk.recycle.list'].update(method='GET', read=True, encoding='json')
OPERATIONS['disk.share.list'].update(method='GET', read=True, encoding='json')
OPERATIONS['disk.search'].update(method='GET', read=True, encoding='json')
for _name, _spec in OPERATIONS.items():
    _resource, _action = _name.split('.', 1)
    if _resource == 'disk' and _action.startswith('share.'):
        _spec['route'] = 'disk:share_create' if _action != 'share.manage' else 'disk:share_manage'
        if _action == 'share.list':
            _spec['permission'] = 'user.view_disk_file'

for resource, model in [('folder', DiskFolder), ('file', DiskFile)]:
    for action, label, fields, required in [
        ('rename', '重命名', {'name': NAME}, ('name',)),
        ('delete', '移入回收站', {}, ()),
        ('restore', '从回收站恢复', {}, ()),
    ]:
        OPERATIONS[f'disk.{resource}.{action}'] = operation(
        f'disk:{resource}_{action}', f'{"delete" if action == "delete" else "change"}_disk_{resource}',
            label + ('文件夹' if resource == 'folder' else '文件'), fields, required,
            key=resource + '_id', model=model, scope=partial(owned_items, model),
            operation='delete' if action == 'delete' else 'restore' if action == 'restore' else 'update',
        )
OPERATIONS['disk.folder.move'] = operation('disk:folder_move', 'change_disk_folder', '移动自己的文件夹',
    {'target_folder_id': OPTIONAL_ID}, ('target_folder_id',), key='folder_id', model=DiskFolder, scope=partial(owned_items, DiskFolder))
OPERATIONS['disk.folder.move']['input_schema']['required'] = []
OPERATIONS['disk.file.star'] = operation('disk:file_star_toggle', 'change_disk_file', '切换自己的文件收藏',
    key='file_id', model=DiskFile, scope=partial(owned_items, DiskFile))

UNSUPPORTED_OPERATIONS = {
    'disk.file.move': '原生 FileMoveView 未注册 URL，不能通过协议调用不存在的路由',
    'disk.file.upload': '需要实际二进制附件上传及病毒/大小校验，不能接受模型提供的存储路径',
    'disk.file.download': '二进制下载由原生受权下载入口承载，不将文件内容注入模型',
    'disk.file.preview': '预览及 OnlyOffice 接口包含文件内容和签名访问地址，未暴露给模型',
    'disk.file.permanent_delete': '物理删除不能由数据库事务回滚，协议仅支持移入回收站',
    'disk.recycle.clear': '批量物理删除缺少逐目标版本确认，未暴露给模型',
    'disk.permission.manage': '原生共享授权变更涉及用户和部门权限集合，需要独立的授权集合预览',
    'disk.share.password': '提取密码不进入对话、操作日志或模型响应，需由原生分享表单设置',
    'project.document.write': '项目文档写入依赖真实附件及上传会话，不接受任意服务器文件路径',
    'project.category.create': '旧分类接口未接收唯一 code 字段，暂不声明可可靠创建多条分类',
    'project.stage.write': '原生通用表单创建响应未返回新记录 ID，无法建立确认后审计目标',
    'project.work_type.write': '原生通用表单创建响应未返回新记录 ID，无法建立确认后审计目标',
}
