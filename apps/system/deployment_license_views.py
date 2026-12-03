from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.http import HttpResponseBadRequest, HttpResponseForbidden, JsonResponse
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from apps.system import deployment


@login_required
@never_cache
@require_http_methods(['GET'])
def status_view(request):
    state = deployment.get_state()
    deployment.start_sync_worker()
    return JsonResponse({'uuid': state.uuid, 'status': deployment.license_status(state), 'relay': None,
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
