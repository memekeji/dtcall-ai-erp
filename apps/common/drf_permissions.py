"""DRF 全局 RBAC 权限类。

配置入口: dtcall/settings.py 的 REST_FRAMEWORK['DEFAULT_PERMISSION_CLASSES']。

判定逻辑（渐进收紧，避免一次性打断存量接口）:
  1. 超管（is_superuser）直接放行；
  2. 未认证用户直接拒绝（由前置的 IsAuthenticated 兜底，这里再防御一次）；
  3. 安全方法（GET/HEAD/OPTIONS）:
       - 路由已在 RBAC_API_MAP 登记且有读权限码 → 校验权限；
       - 未登记 → 放行（读接口渐进收紧）；
  4. 写方法（POST/PUT/PATCH/DELETE）:
       - 已登记 → 必须持有对应权限码，否则 403；
       - 未登记 → 放行并记录一次 WARNING 日志（供 audit_api_permissions 输出收紧清单）。

权限码复用 apps.common.permission_utils.user_has_permission，
路径归一化规则与 apps.common.rbac_api_map 保持一致（数字段替换为 {pk}）。
"""

import logging

from rest_framework.permissions import BasePermission

from apps.common.permission_utils import user_has_permission
from apps.common.rbac_api_map import RBAC_API_MAP

logger = logging.getLogger('apps')

# 已告警过的未登记写路由，避免日志刷屏
_unmapped_warned: set = set()


def normalize_api_path(path: str) -> str:
    """把请求路径中的纯数字段归一化为 {pk}，用于匹配登记表键。"""
    if not path:
        return ''
    segments = path.strip().split('/')
    normalized = '/'.join(
        '{pk}' if segment.isdigit() else segment
        for segment in segments
    )
    if not normalized.endswith('/'):
        normalized += '/'
    return normalized


class RBACPermission(BasePermission):
    message = '缺少访问该接口所需的权限。'

    def has_permission(self, request, view) -> bool:
        user = getattr(request, 'user', None)

        if user is not None and getattr(user, 'is_superuser', False):
            return True

        if user is None or not getattr(user, 'is_authenticated', False):
            return False

        method = (request.method or '').upper()
        normalized_path = normalize_api_path(getattr(request, 'path', ''))
        permission_code = RBAC_API_MAP.get((method, normalized_path))

        if permission_code is None:
            if method not in ('GET', 'HEAD', 'OPTIONS'):
                route_key = (method, normalized_path)
                if route_key not in _unmapped_warned:
                    _unmapped_warned.add(route_key)
                    logger.warning(
                        '[RBAC] unmapped mutating route: %s %s',
                        method, getattr(request, 'path', normalized_path),
                    )
            return True

        return user_has_permission(user, permission_code)
