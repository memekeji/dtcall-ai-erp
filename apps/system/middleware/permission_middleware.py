"""
权限控制中间件
用于拦截所有请求并检查用户是否有相应的权限
"""
from django.http import HttpResponseForbidden, HttpResponseNotFound, HttpResponseRedirect, JsonResponse, HttpResponse
from django.template.loader import render_to_string
from django.urls import Resolver404, resolve
from django.contrib.auth import logout
from django.core.cache import cache
from apps.user.models.menu import MENU_CACHE_VERSION_KEY
import logging

logger = logging.getLogger('django')

PERMISSION_CACHE_TIMEOUT = 5 * 60
SELF_SERVICE_ROUTES = {'user:employee_center', 'user:employee_center_update', 'home:menu_navigation'}


def permission_popup(request, message='您没有权限访问该页面'):
    response = HttpResponseForbidden(render_to_string('403.html', {'permission_message': message}))
    response['Cache-Control'] = 'no-store'
    response['X-Frame-Options'] = 'SAMEORIGIN'
    return response


class PermissionMiddleware:
    """
    权限控制中间件
    拦截所有请求，检查用户是否有相应的权限
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        path = request.path
        if path.startswith('/media/backups/'):
            return HttpResponseNotFound()

        if self._should_skip_permission_check(path):
            return self.get_response(request)

        if not request.user.is_authenticated:
            return self._handle_unauthenticated(request, path)

        if hasattr(request.user, 'status') and request.user.status != 1:
            logout(request)
            return self._handle_unauthenticated(request, path)

        if hasattr(request.user, 'is_superuser') and request.user.is_superuser:
            return self._handle_response(request)

        if not self._has_permission(request, path):
            logger.warning(f"用户 {request.user.username} 尝试访问无权限的URL: {path}")
            if self._is_ajax_request(request):
                return JsonResponse({'code': 403, 'msg': '您没有权限执行此操作'}, status=403)
            return permission_popup(request)

        return self._handle_response(request)

    def _handle_response(self, request):
        response = self.get_response(request)
        if (response.status_code == 403 and request.method in ('GET', 'HEAD')
                and not self._is_ajax_request(request)
                and response.get('Content-Type', '').startswith('text/html')):
            return permission_popup(request)
        return response

    def _handle_unauthenticated(self, request, path):
        """处理未登录用户请求"""
        from django.urls import reverse
        login_url = reverse('user:login')

        is_ajax = self._is_ajax_request(request)

        if is_ajax:
            return JsonResponse({
                'code': 401,
                'msg': '登录已过期，请重新登录',
                'data': {
                    'redirect_url': login_url
                }
            }, status=401)

        is_iframe = self._is_iframe_request(request)
        if is_iframe:
            return HttpResponse(
                f'<script>window.top.location.href = "{login_url}";</script>')

        return HttpResponseRedirect(login_url)

    def _should_skip_permission_check(self, path):
        if path in ('/', '/logout/'):
            return True
        if path.startswith(('/api/', '/project/api/')):
            try:
                match = resolve(path)
            except Resolver404:
                return False
            # Only delegate routes with explicit DRF role enforcement, after DRF authentication.
            from apps.user.api_permissions import RoleActionPermission
            view_class = getattr(match.func, 'cls', None)
            if RoleActionPermission in getattr(view_class, 'permission_classes', ()):
                return True
            if match.view_name in {'token_obtain_pair', 'token_refresh', 'token_verify'}:
                return True
        # ONLYOFFICE receives a server-generated, expiring document token, not a browser session.
        if path.startswith(('/personal/minutes/preview/document/', '/project/document/onlyoffice/')):
            try:
                return resolve(path).view_name in {
                    'personal:minutes_preview_document', 'project:project_document_onlyoffice_file',
                    'project:project_document_onlyoffice_callback',
                }
            except Resolver404:
                return False

        skip_urls = [
            '/user/login/', '/user/logout/', '/user/login-submit/',
            '/user/captcha/',
            '/static/', '/media/', '/favicon.ico', '/captcha/',
            '/system/version/health/',
            '/system/deployment/',
            '/admin/', '/home/main/', '/home/dashboard/',
            '/home/quick-menus/', '/home/menu-usage/',
            '/get-new-captcha/', '/api/common/', '/setup/database/',
            '/disk/share/view/', '/disk/share/download/',
            '/disk/share/folder/', '/disk/share/preview/',
            '/disk/share/action/',
            '/disk/preview/',
            '/disk/onlyoffice/editor/',
            '/disk/onlyoffice/config/',
            '/disk/onlyoffice/document/',
            '/disk/onlyoffice/callback/',
        ]
        if path.startswith('/home/dashboard/'):
            return path == '/home/dashboard/'
        return any(path.startswith(url) for url in skip_urls)

    def _is_ajax_request(self, request):
        """检测是否为AJAX请求"""
        x_requested_with = request.META.get('HTTP_X_REQUESTED_WITH', '')
        return x_requested_with == 'XMLHttpRequest'

    def _is_iframe_request(self, request):
        """检测请求是否来自iframe"""
        referer = request.META.get('HTTP_REFERER', '')
        host = request.META.get('HTTP_HOST', '')
        return bool(referer and host in referer)

    def _has_permission(self, request, path):
        try:
            from apps.system.context_processors import get_permission_from_src, route_permission_requirement
            from apps.user.models import Menu
            from django.core.cache import cache

            resolver_match = resolve(request.path_info)
            if resolver_match.view_name in SELF_SERVICE_ROUTES:
                return True
            permission_required = route_permission_requirement(resolver_match)

            if permission_required:
                if isinstance(permission_required, str):
                    return self._check_permission(request, permission_required)
                elif isinstance(permission_required, (list, tuple)):
                    return any(self._check_permission(request, perm)
                               for perm in permission_required)

            perm_codename = get_permission_from_src(path)
            if perm_codename:
                if isinstance(perm_codename, (list, tuple, set)):
                    return any(
                        self._check_permission(request, permission)
                        for permission in perm_codename
                    )
                return self._check_permission(request, perm_codename)

            menu_cache_version = cache.get(MENU_CACHE_VERSION_KEY, 1)
            cache_key = f'menu_path_v{menu_cache_version}_{path}'
            menu = None

            try:
                menu = cache.get(cache_key)
                if menu is None:
                    menu = Menu.objects.filter(src=path, status=1).first()
                    if menu:
                        cache.set(cache_key, menu, PERMISSION_CACHE_TIMEOUT)
            except Exception:
                menu = Menu.objects.filter(src=path, status=1).first()

            menu_permission_required = getattr(
                menu, 'permission_required', None) if menu else None
            if menu_permission_required:
                return self._check_permission(
                    request, menu_permission_required)

            app_label = resolver_match.app_name or resolver_match.view_name.split(':')[
                0]
            return request.user.has_module_perms(app_label)
        except Exception as e:
            logger.error(f"权限检查失败: {e}")
            # Permission checks fail closed: an unresolved route or broken
            # permission lookup must never become an implicit allow.
            return False

    def _check_permission(self, request, permission_required):
        if not permission_required:
            return True

        if hasattr(request.user, 'is_superuser') and request.user.is_superuser:
            return True

        full_perm = permission_required
        if '.' not in full_perm:
            full_perm = f'user.{permission_required}'

        return request.user.has_perm(full_perm)
