import json

from cryptography.fernet import InvalidToken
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
    state = deployment.get_state()
    try:
        base = deployment.official_base()
    except ValueError:
        base = ''
    official = base == deployment.OFFICIAL_LICENSE_BASE
    if request.method == 'POST':
        if len(request.body) > 2048:
            return JsonResponse({'msg': '授权响应过大'}, status=400)
        try:
            envelope = json.loads(request.body)
        except (ValueError, UnicodeError):
            return JsonResponse({'msg': '授权响应格式不正确'}, status=400)
        accepted = bool(state.uuid and deployment.accept_license(envelope, state.uuid))
        if official and not state.uuid:
            accepted = deployment.accept_bound_license(envelope)
        state = deployment.get_state()
        # A newer check may have completed in another browser or worker.
        if not accepted and (state.license is None or envelope != state.license):
            return JsonResponse({'msg': '授权签名、身份或时序校验未通过'}, status=400)
    status = deployment.license_status(state)
    relay = None
    if request.method == 'GET' and base and (status != 'active' or state.last_verified_at + deployment.VERIFY_INTERVAL <= deployment.now_ms()):
        try:
            deployment._license_verifier()
            if official:
                relay = {'url': f'{base}/sync', 'body': deployment.deployment_proof(state)}
                if state.uuid and not deployment._license_bound(state):
                    relay['legacyUrl'] = f'{base}/verify'
            elif state.uuid:
                relay = {'url': f'{base}/{deployment.verification_endpoint(base)}', 'body': {'uuid': state.uuid}}
        except (InvalidToken, OSError, ValueError):
            pass
    return JsonResponse({'uuid': state.uuid, 'status': status, 'relay': relay,
                         'needsChoice': request.user.is_superuser and state.telemetry_choice is None
                         and not deployment.telemetry_forced_off(state)})


@login_required
@never_cache
@require_http_methods(['GET', 'POST'])
def settings_view(request):
    if not request.user.is_superuser:
        return HttpResponseForbidden('仅部署管理员可以管理授权与统计。')
    if request.method == 'POST':
        action = request.POST.get('action')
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
        'delete_pending': state.delete_pending,
    })
