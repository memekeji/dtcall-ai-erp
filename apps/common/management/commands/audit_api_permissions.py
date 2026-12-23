"""离线扫描 DRF 路由覆盖情况，输出未登记的写方法路由清单。

使用方式:
    python manage.py audit_api_permissions
"""

import re

from django.core.management.base import BaseCommand
from django.urls import get_resolver


HTTP_MUTATING = {'POST', 'PUT', 'PATCH', 'DELETE'}
_pk_re = re.compile(r'<[^>]*pk[^>]*>|(?:<[^>]+>)|(\(\?P<pk>[^)]+\))')


def _normalize_route(pattern_str: str) -> str:
    """把路由模式中的参数段归一化为 {pk}，以便与登记表键比较。"""
    # URLPattern string pattern like 'api/projects/(?P<pk>[^/.]+)/'
    # or RoutePattern like 'api/projects/<int:pk>/'
    s = str(pattern_str)
    s = re.sub(r'<[^>]+>', '{pk}', s)
    s = re.sub(r'\(\?P<\w+>[^)]+\)', '{pk}', s)
    if not s.startswith('/'):
        s = '/' + s
    if not s.endswith('/'):
        s += '/'
    return s


def _collect_drf_routes(resolver, prefix=''):
    """递ively collect (methods_set, normalized_path) for DRF APIView routes."""
    from rest_framework.views import APIView

    results = []
    for pattern in getattr(resolver, 'url_patterns', []):
        from django.urls import URLResolver, URLPattern
        current_prefix = prefix + str(getattr(pattern, 'pattern', ''))
        if isinstance(pattern, URLResolver):
            results.extend(_collect_drf_routes(pattern, current_prefix))
        elif isinstance(pattern, URLPattern):
            callback = getattr(pattern, 'callback', None)
            if callback is None:
                continue
            view_cls = getattr(callback, 'cls', None)
            if view_cls is None or not (
                isinstance(view_cls, type) and issubclass(view_cls, APIView)
            ):
                continue
            # Determine allowed HTTP methods
            actions = getattr(callback, 'actions', None)
            if actions:
                methods = {m.upper() for m in actions.keys()}
            else:
                methods = {
                    m.upper()
                    for m in getattr(view_cls, 'http_method_names', [])
                    if m not in ('options', 'head', 'trace')
                }
            normalized = _normalize_route(current_prefix)
            results.append((methods, normalized, f'{view_cls.__module__}.{view_cls.__name__}'))
    return results


class Command(BaseCommand):
    help = '离线审计 DRF 路由 vs RBAC 登记表，输出未登记的写方法路由清单'

    def handle(self, *args, **options):
        from apps.common.rbac_api_map import RBAC_API_MAP

        resolver = get_resolver()
        all_routes = _collect_drf_routes(resolver)

        self.stdout.write(f'DRF 路由总数: {len(all_routes)}')
        self.stdout.write(f'RBAC 登记表条目数: {len(RBAC_API_MAP)}')
        self.stdout.write('')

        unmapped = []
        for methods, path, view_name in all_routes:
            for method in sorted(methods & HTTP_MUTATING):
                if (method, path) not in RBAC_API_MAP:
                    unmapped.append((method, path, view_name))

        if not unmapped:
            self.stdout.write(self.style.SUCCESS('所有写方法路由均已登记。'))
            return

        self.stdout.write(
            self.style.WARNING(f'未登记的写方法路由（共 {len(unmapped)} 条，当前放行+警告）:')
        )
        for method, path, view_name in sorted(unmapped, key=lambda x: x[1]):
            self.stdout.write(f'  {method:7s} {path:60s} # {view_name}')
