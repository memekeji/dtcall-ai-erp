"""Report explicit MCP contracts without treating URL counts as feature coverage."""

import inspect
import json

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.urls import URLResolver, get_resolver

from apps.ai.services.mcp_runtime import project_mcp_runtime
from apps.ai.services.native_mcp import native_mcp_registry


def business_routes(patterns, prefix='', namespaces=()):
    for pattern in patterns:
        route = prefix + str(pattern.pattern)
        if isinstance(pattern, URLResolver):
            nested_namespaces = namespaces + ((pattern.namespace,) if pattern.namespace else ())
            yield from business_routes(pattern.url_patterns, route, nested_namespaces)
            continue
        if not pattern.name:
            continue
        callback = pattern.callback
        # DRF router callbacks expose the owning ViewSet as ``cls`` while
        # ``inspect.unwrap`` points at rest_framework.views.APIView.dispatch.
        # Prefer the concrete class so router-backed business endpoints are
        # included in the audit and can be matched to native MCP contracts.
        view = (
            getattr(callback, 'view_class', None)
            or getattr(callback, 'cls', None)
            or inspect.unwrap(callback)
        )
        if not getattr(view, '__module__', '').startswith('apps.'):
            continue
        namespace = ':'.join(namespaces)
        name = f'{namespace}:{pattern.name}' if namespace else pattern.name
        yield {
            'name': name,
            'pattern': route,
            'view': f'{view.__module__}.{view.__qualname__}',
        }


def build_report(user):
    capabilities = project_mcp_runtime.capabilities(user)
    available = {
        item['resource'].removeprefix('native:') for item in capabilities
        if item['resource'].startswith('native:')
    }
    native = []
    for name, operation in sorted(native_mcp_registry.operations.items()):
        native.append({
            'name': name,
            'label': native_mcp_registry._value(operation, 'label', name),
            'route': native_mcp_registry._value(operation, 'route'),
            'method': native_mcp_registry._value(operation, 'method'),
            'permission': native_mcp_registry._value(operation, 'permission'),
            'available_to_audit_user': name in available,
            'unsupported_reason': native_mcp_registry._value(operation, 'unsupported'),
            'response_adapter': 'template_context' if native_mcp_registry._value(operation, 'read_context') else 'json',
        })
    generic = [
        {key: item.get(key) for key in (
            'id', 'resource', 'module', 'intent_mode', 'operations', 'permission_code', 'execution_mode',
        )}
        for item in capabilities if not item['resource'].startswith('native:')
    ]
    generic.sort(key=lambda item: (item['resource'], item['intent_mode'], item.get('id') or ''))
    mapped, unmapped = [], []
    routes = sorted(business_routes(get_resolver().url_patterns), key=lambda row: (row['name'], row['pattern']))
    registered = {}
    for item in native:
        if item['route'] and not item['unsupported_reason']:
            registered.setdefault((item['route'], item['method']), []).append(item)
    for route in routes:
        operations = [
            operation for method in ('GET', 'POST', 'PUT', 'PATCH', 'DELETE')
            for operation in registered.get((route['name'], method), [])
        ]
        if operations:
            mapped.append({
                **route,
                'registered_methods': sorted({item['method'] for item in operations}),
                'operations': [item['name'] for item in operations],
                'available_operations': [item['name'] for item in operations if item['available_to_audit_user']],
            })
        else:
            unmapped.append(route)
    route_names = {row['name'] for row in routes}
    unresolved = [item['name'] for item in native if not item['unsupported_reason'] and item['route'] not in route_names]
    return {
        'scope': {
            'mode': 'user' if user.pk is not None else 'configured_superuser',
            'user_id': user.pk,
            'username': user.username,
            'module_configuration': 'current',
            'route_selection': 'named routes whose callbacks belong to apps.*',
        },
        'notes': [
            '未映射路由不等于一定不支持；通用 adapter 的资源能力需要与业务路由人工对照。',
            'UI 页面不会因同模块存在通用资源能力而被算作已映射。',
            '原生映射仅表示注册了该路由的所列 HTTP 方法，不证明该路由所有方法和业务流程均已覆盖。',
            '可用能力按审计用户权限及当前模块启用配置过滤；本命令不执行查询或写入业务数据。',
            '默认 configured_superuser 为未保存的审计身份，不代表任一实际登录用户；--user-id 可检查实际用户。',
            '上传接口安全契约：认证及精确导入/变更权限、单文件大小上限、扩展名与内容格式校验、附件不接受路径字段、导入幂等、防跨租户记录关联，并保留上传审计信息；收货回执还必须校验送货单已送达及日期。',
            '下载接口安全契约：复用登录用户精确读取权限与数据范围、强制过滤和限量/流式输出、固定安全文件名、CSV 公式注入防护，并写入导出审计。',
        ],
        'summary': {
            'named_business_routes': len(routes),
            'native_registered_operations': len(native),
            'native_available_operations': sum(item['available_to_audit_user'] for item in native),
            'native_explicitly_unsupported_operations': sum(bool(item['unsupported_reason']) for item in native),
            'native_mapped_routes': len(mapped),
            'generic_capabilities': len(generic),
            'routes_without_direct_native_mapping': len(unmapped),
            'unresolved_native_operations': len(unresolved),
        },
        'native_operations': native,
        'generic_capabilities': generic,
        'native_mapped_routes': mapped,
        'unmapped_routes': unmapped,
        'unresolved_native_operations': unresolved,
    }


class Command(BaseCommand):
    help = '审计 MCP 原生操作、通用资源能力和未直接映射的项目路由，不将路由数量视为功能覆盖率。'

    def add_arguments(self, parser):
        parser.add_argument('--format', choices=('text', 'json'), default='text')
        parser.add_argument('--user-id', type=int, help='按指定用户的实际权限检查可用能力')

    def handle(self, *args, **options):
        user_model = get_user_model()
        if options['user_id'] is None:
            user = user_model(username='mcp-coverage-audit', is_superuser=True, is_active=True, status=1)
        else:
            try:
                user = user_model.objects.get(pk=options['user_id'])
            except user_model.DoesNotExist as exc:
                raise CommandError('指定的审计用户不存在') from exc
        report = build_report(user)
        if options['format'] == 'json':
            self.stdout.write(json.dumps(report, ensure_ascii=False, indent=2))
            return
        self.stdout.write(f"审计范围: {report['scope']['mode']} / {report['scope']['username']}")
        for note in report['notes']:
            self.stdout.write(note)
        self.stdout.write('\n计数（不计算功能覆盖率）')
        for key, value in report['summary'].items():
            self.stdout.write(f'{key}: {value}')
        self.stdout.write('\n原生已注册操作')
        for item in report['native_operations']:
            state = '可用' if item['available_to_audit_user'] else '当前身份不可用'
            if item['unsupported_reason']:
                state = '未开放: ' + item['unsupported_reason']
            self.stdout.write(f"{item['name']} | {item['method']} {item['route']} | {item['permission']} | {state}")
        self.stdout.write('\n通用资源能力（需要人工对照路由）')
        for item in report['generic_capabilities']:
            self.stdout.write(f"{item['resource']} | {item['intent_mode']} | {','.join(item['operations'])} | {item['permission_code'] or ''}")
        self.stdout.write('\n原生已映射路由（仅所列方法）')
        for item in report['native_mapped_routes']:
            self.stdout.write(f"{item['name']} | {item['pattern']} | {','.join(item['registered_methods'])} | {','.join(item['operations'])}")
        self.stdout.write('\n明确未开放的原生操作')
        for item in report['native_operations']:
            if item['unsupported_reason']:
                self.stdout.write(f"{item['name']} | {item['unsupported_reason']}")
        self.stdout.write('\n未直接映射路由（包含 UI 页面，未映射不等于不支持）')
        for item in report['unmapped_routes']:
            self.stdout.write(f"{item['name']} | {item['pattern']} | {item['view']}")
        self.stdout.write('\n未找到项目路由的原生注册项')
        for name in report['unresolved_native_operations']:
            self.stdout.write(name)
