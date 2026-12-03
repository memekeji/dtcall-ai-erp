import json

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.http import HttpResponseBadRequest, HttpResponseForbidden, JsonResponse
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from apps.system import deployment


@login_required
@never_cache
@require_http_methods(['GET', 'POST'])
def status_view(request):
    if request.method == 'POST':
        try:
            payload = json.loads(request.body) if len(request.body) <= 2048 else None
        except (ValueError, UnicodeError):
            payload = None
        if not deployment.accept_relay(payload):
            return JsonResponse({'msg': '未能核验官网授权响应'}, status=400)
    state = deployment.get_state()
    if request.method == 'GET' and settings.DTCALL_DEPLOYMENT_WORKER:
        state = deployment.observe_deployment_domain(state, request)
        state = deployment.sync_license_if_due(state)
    relay = deployment.relay_offer(state) if request.method == 'GET' else None
    return JsonResponse({'uuid': state.uuid, 'status': deployment.license_status(state), 'relay': relay,
                         'needsChoice': request.user.is_superuser and state.telemetry_choice != 'declined'
                         and state.data.get('consent_version') != deployment.CONSENT_VERSION
                         and not deployment.telemetry_forced_off(state)})


@login_required
@never_cache
@require_http_methods(['GET', 'POST'])
def settings_view(request):
    if not request.user.is_superuser:
        return HttpResponseForbidden('仅部署管理员可以管理授权与统计。')
    if request.method == 'POST':
        action = request.POST.get('action')
        enabling = action == 'accept' or (action == 'save' and request.POST.get('enabled') == '1')
        if enabling and request.POST.get('consent_version') != deployment.CONSENT_VERSION:
            return HttpResponseBadRequest('统计协议已更新，请刷新页面后重新确认。')
        if action == 'verify':
            deployment.refresh_license()
        elif action == 'save':
            deployment.set_telemetry(request.POST.get('enabled') == '1')
        elif action in {'accept', 'decline'}:
            deployment.set_telemetry(action == 'accept')
            if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                return JsonResponse({'ok': True})
        else:
            return HttpResponseBadRequest('无效的操作')
        return redirect('system:deployment_settings')
    state = deployment.get_state()
    return render(request, 'config/deployment.html', {
        'deployment_status': deployment.license_status(state), 'uuid': state.uuid,
        'forced_off': deployment.telemetry_forced_off(state), 'env_disabled': settings.TELEMETRY_DISABLED,
        'choice': state.telemetry_choice,
        'consent_version': deployment.CONSENT_VERSION,
        'delete_pending': state.delete_pending,
    })
