import json
import re
import secrets
from urllib.parse import parse_qs

import httpx
from cryptography.fernet import InvalidToken
from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.http import HttpResponseBadRequest, HttpResponseForbidden, JsonResponse
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from apps.system import deployment

RENEWABLE = {'expired', 'commercial_required'}
PLAN_ID = re.compile(r'[A-Za-z0-9][A-Za-z0-9_-]{1,63}')


@login_required
@never_cache
@require_http_methods(['GET', 'POST'])
def status_view(request):
    verified = None
    if request.method == 'POST':
        try:
            payload = json.loads(request.body) if len(request.body) <= 2048 else None
        except (ValueError, UnicodeError):
            payload = None
        if payload in ({'refreshRenewal': True}, {'refreshAuthorization': True}):
            if not request.user.is_superuser:
                return HttpResponseForbidden('仅部署管理员可以验证续费结果。')
            verified = deployment.refresh_license()
        elif deployment.accept_relay(payload):
            verified = True
        else:
            return JsonResponse({'msg': '未能核验官网授权响应'}, status=400)
    state = deployment.get_state()
    if request.method == 'GET' and settings.DTCALL_DEPLOYMENT_WORKER:
        state = deployment.observe_deployment_domain(state, request)
        state = deployment.sync_license_if_due(state)
    relay = deployment.relay_offer(state, force=verified is False) if request.method == 'GET' or verified is False else None
    status = deployment.license_status(state)
    return JsonResponse({'uuid': state.uuid, 'status': status, 'relay': relay, 'verified': verified,
                         'canVerify': request.user.is_superuser,
                         **({'sync': {
                             key: state.data.get(key) for key in (
                                 'license_last_attempt_at', 'license_last_error',
                                 'telemetry_last_attempt_at', 'telemetry_last_error', 'reported_at',
                             )
                         }} if request.user.is_superuser else {}),
                         'canRenew': request.user.is_superuser and bool(state.uuid) and status in RENEWABLE,
                         'needsChoice': request.user.is_superuser and state.telemetry_choice != 'declined'
                         and state.data.get('consent_version') != deployment.CONSENT_VERSION
                         and not deployment.telemetry_forced_off(state)})


@login_required
@never_cache
@require_GET
def renewal_plans_view(request):
    if not request.user.is_superuser:
        return HttpResponseForbidden('仅部署管理员可以办理续费。')
    state = deployment.get_state()
    if not state.uuid or deployment.license_status(state) not in RENEWABLE:
        return JsonResponse({'plans': []}, status=409)
    try:
        data = deployment.request_official('payments/plans', {}, method='GET')
    except httpx.HTTPStatusError as exc:
        message = ''
        try:
            payload = exc.response.json()
            if isinstance(payload, dict) and isinstance(payload.get('message'), str):
                message = payload['message'].strip()[:180]
        except (ValueError, UnicodeError):
            pass
        return JsonResponse({'msg': message or '官网续费套餐暂不可用，请稍后重试。'}, status=503)
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        return JsonResponse({'msg': '官网续费套餐暂不可用，请稍后重试。'}, status=503)
    can_purchase, availability_message = True, ''
    if isinstance(data, dict):
        can_purchase = data.get('checkoutEnabled') is True
        availability_message = data.get('availabilityMessage', '')
        data = data.get('plans')
    if not isinstance(data, list) or not isinstance(availability_message, str):
        return JsonResponse({'msg': '官网返回的套餐数据无效。'}, status=502)
    plans = []
    for item in data:
        if not isinstance(item, dict):
            continue
        plan_id, name = item.get('id'), item.get('name')
        days, cents = item.get('durationDays'), item.get('priceCents')
        if (not isinstance(plan_id, str) or not PLAN_ID.fullmatch(plan_id)
                or not isinstance(name, str) or not name.strip() or type(days) is not int or not 1 <= days <= 3650
                or type(cents) is not int or cents <= 0):
            continue
        plans.append({'id': plan_id, 'name': name, 'description': str(item.get('description', ''))[:240],
                      'durationDays': days, 'priceCents': cents})
    return JsonResponse({'plans': plans, 'canPurchase': can_purchase,
                         'availabilityMessage': availability_message[:180]})


@login_required
@never_cache
@require_POST
def create_renewal_order_view(request):
    if not request.user.is_superuser:
        return HttpResponseForbidden('仅部署管理员可以办理续费。')
    try:
        payload = json.loads(request.body) if len(request.body) <= 2048 else None
    except (ValueError, UnicodeError):
        payload = None
    if not isinstance(payload, dict) or set(payload) != {'planId', 'priceCents', 'durationDays'}:
        return HttpResponseBadRequest('续费套餐无效。')
    plan_id, cents, days = payload['planId'], payload['priceCents'], payload['durationDays']
    if (not isinstance(plan_id, str) or not PLAN_ID.fullmatch(plan_id) or type(cents) is not int
            or not 1 <= cents <= 10_000_000_000 or type(days) is not int or not 1 <= days <= 3650):
        return HttpResponseBadRequest('续费套餐无效。')
    state = deployment.get_state()
    if not state.uuid or deployment.license_status(state) not in RENEWABLE:
        return JsonResponse({'msg': '当前授权状态不需要在线续费。'}, status=409)
    try:
        binding = deployment.direct_binding(state)
        secret = deployment._instance_secret(state)
        request_id = secrets.token_hex(16)
        issued_at = deployment.now_ms()
        body = {'uuid': state.uuid, 'planId': plan_id, 'machineCode': binding['machineCode'],
                'domain': binding['domain'], 'requestId': request_id, 'issuedAt': issued_at,
                'priceCents': cents, 'durationDays': days,
                'proof': deployment._relay_mac(state, 'renewal-order', state.uuid, binding['machineCode'],
                                               binding['domain'], plan_id, request_id, issued_at, cents, days)}
        result = deployment.request_official('orders', body, headers={'Authorization': 'Bearer ' + secret}, timeout=10)
        if not isinstance(result, dict):
            raise ValueError('invalid order response')
        order_no, checkout_url = result.get('orderNo'), result.get('checkoutUrl')
        if not isinstance(order_no, str) or not re.fullmatch(r'[A-Za-z0-9_-]{8,64}', order_no) or not isinstance(checkout_url, str):
            raise ValueError('invalid order checkout URL')
        checkout = httpx.URL(checkout_url)
        trusted = httpx.URL(deployment.direct_service_base())
        fragment = parse_qs(checkout.fragment)
        if (checkout.scheme != trusted.scheme or checkout.host != trusted.host or checkout.port != trusted.port
                or checkout.path != '/renewal' or checkout.userinfo or checkout.query
                or fragment.get('orderNo') != [order_no] or not re.fullmatch(r'[A-Za-z0-9_-]{40,64}', fragment.get('token', [''])[0])):
            raise ValueError('untrusted order checkout URL')
        return JsonResponse({'orderNo': order_no, 'checkoutUrl': checkout_url,
                             'planName': str(result.get('planName', '')), 'durationDays': result.get('durationDays'),
                             'amountCents': result.get('amountCents')})
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code == 409:
            return JsonResponse({'msg': '套餐或部署状态已变化，或已有待支付订单。请刷新套餐或返回已打开的支付页。'}, status=409)
        return JsonResponse({'msg': '官网暂时无法创建续费订单。'}, status=502)
    except (httpx.HTTPError, httpx.InvalidURL, InvalidToken, OSError, ValueError, KeyError, TypeError):
        return JsonResponse({'msg': '无法创建续费订单，请检查官网连接和部署身份。'}, status=502)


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
