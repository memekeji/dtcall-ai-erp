import re
import time
from contextlib import ExitStack

from django.conf import settings
from django.core.exceptions import PermissionDenied
from django.db import DatabaseError, connections
from django.http import JsonResponse

from apps.system import release_guard
from apps.system import deployment
from apps.system.deployment import get_state, license_status, observe_clock, start_sync_worker

READ_ONLY_MESSAGE = '部署授权已到期或待验证，当前仅可查询和导出，请联系管理员续期。'
SAFE_METHODS = {'GET', 'HEAD', 'OPTIONS'}
EXEMPT_ROUTES = {
    'database_setup', 'user:login', 'user:login-submit', 'user:logout', 'logout',
    'token_obtain_pair', 'token_refresh', 'token_verify', 'system:deployment_status',
    'system:deployment_settings', 'system:deployment_renewal_plans',
    'system:deployment_create_order', 'system:update_health_api',
}
EXEMPT_PATHS = {'/user/login/', '/user/login-submit/', '/user/logout/'}
AUDIT_INSERT = re.compile(r'^INSERT INTO\s+["`\[]?(?:system_log|system_operation_log|crm_data_export_audit)["`\]]?\s*\(', re.I)


class DeploymentReadOnly(PermissionDenied):
    pass


def writes_allowed():
    try:
        state = get_state()
        now = int(time.time() * 1000)
        if not observe_clock(state, now):
            state = get_state()
        status = license_status(state, now)
        if status == 'active' and release_guard.PUBLIC_KEY:
            release_guard.verify_runtime(settings.BASE_DIR)
            claims = deployment._verify_signature(state.license, state.uuid)
            if not claims or 'business.write' not in claims.get('features', []):
                return False
        return status == 'active' or (not release_guard.PUBLIC_KEY and status == 'initial_grace' and not settings.DTCALL_DEPLOYMENT_WORKER)
    except (DatabaseError, ValueError, KeyError):
        return False


def _read_queries_only(execute, sql, params, many, context):
    query = str(sql).lstrip()
    command = query.split(maxsplit=1)
    if command and (command[0].upper() in {'SELECT', 'SHOW', 'BEGIN', 'SAVEPOINT', 'RELEASE', 'ROLLBACK'} or AUDIT_INSERT.match(query)):
        return execute(sql, params, many, context)
    raise DeploymentReadOnly(READ_ONLY_MESSAGE)


class DeploymentLicenseMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def process_exception(self, request, exception):
        if isinstance(exception, DeploymentReadOnly):
            return self._locked()

    @staticmethod
    def _locked():
        return JsonResponse({'code': 423, 'msg': READ_ONLY_MESSAGE}, status=423)

    def __call__(self, request):
        from django.urls import Resolver404, resolve

        if request.path_info.startswith(('/static/', '/media/')):
            return self.get_response(request)
        if settings.DTCALL_DEPLOYMENT_WORKER:
            state = get_state()
            if not state.data.get('deployment_domain'):
                deployment.observe_deployment_domain(state, request)
        try:
            route = resolve(request.path_info).view_name
        except Resolver404:
            route = ''
        if route in EXEMPT_ROUTES or request.path_info in EXEMPT_PATHS:
            return self.get_response(request)
        start_sync_worker()
        if writes_allowed():
            return self.get_response(request)
        if request.method not in SAFE_METHODS:
            return self._locked()
        request.deployment_read_only = True
        with ExitStack() as stack:
            for connection in connections.all():
                stack.enter_context(connection.execute_wrapper(_read_queries_only))
            try:
                return self.get_response(request)
            except DeploymentReadOnly:
                return self._locked()
