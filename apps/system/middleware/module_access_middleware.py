from django.http import JsonResponse

from apps.system.decorators.module_check import get_module_from_request
from apps.system.middleware.permission_middleware import permission_popup


SKIP_PATH_PREFIXES = (
    '/static/',
    '/media/',
    '/favicon.ico',
    '/setup/database/',
    '/user/login/',
    '/user/login-submit/',
    '/user/logout/',
    '/captcha/',
    '/get-new-captcha/',
)


class ModuleAccessMiddleware:
    """Block every route owned by a disabled business module."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.path.startswith(SKIP_PATH_PREFIXES):
            return self.get_response(request)

        module = get_module_from_request(request)
        if module is None or module.is_active:
            return self.get_response(request)

        message = f'模块“{module.name}”已关闭，无法访问'
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return JsonResponse({
                'code': 403,
                'msg': message,
                'data': {'module_code': module.code},
            }, status=403)
        return permission_popup(request, message)
