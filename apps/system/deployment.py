import base64
import hashlib
import hmac
import io
import json
import logging
import os
import re
import secrets
import threading
import time
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from uuid import UUID

import httpx
from cryptography.exceptions import InvalidSignature
from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from django.conf import settings
from django.core.exceptions import DisallowedHost
from django.db import DatabaseError, close_old_connections
from django.http.request import split_domain_port
from PIL import Image

from apps.user.models import SystemConfiguration
from apps.system.models import DeploymentRecord
from apps.system import release_guard

logger = logging.getLogger(__name__)
TEN_DAYS = 10 * 24 * 60 * 60 * 1000
SEVEN_DAYS = 7 * 24 * 60 * 60 * 1000
CONSENT_VERSION = '2'
RETRY_DELAY = 5 * 60 * 1000
VERIFY_INTERVAL = 60 * 60 * 1000
CLOCK_SKEW = 5 * 60 * 1000
RELAY_WINDOW = 2 * 60 * 1000
OFFICIAL_LICENSE_BASE = 'https://www.dtcall.cn/api/public/deployments'
DOMAIN = re.compile(r'(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z](?:[a-z0-9-]{0,61}[a-z0-9])?')
_sync_lock = threading.Lock()
_worker_pid = None


def now_ms():
    return int(time.time() * 1000)


def telemetry_forced_off(state=None):
    return settings.TELEMETRY_DISABLED or (state or get_state()).data.get('telemetry_cli_locked', False)


def _fernet():
    digest = hmac.new(settings.SECRET_KEY.encode(), b'dtcall-deployment-key-v1', hashlib.sha256).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def _default_data():
    now = int(time.time() * 1000)
    return {
        'instance_key': _fernet().encrypt(secrets.token_urlsafe(32).encode()).decode(),
        'uuid': '', 'license': None, 'initialized_at': now, 'last_verified_at': 0,
        'highest_clock': now, 'telemetry_choice': None, 'telemetry_enabled': True,
        'consent_at': 0, 'reported_at': 0, 'telemetry_due': 0, 'license_due': 0,
        'telemetry_epoch': 1, 'delete_pending': False,
    }


@dataclass
class DeploymentState:
    data: dict
    snapshot: str

    def __getattr__(self, name):
        try:
            return self.data[name]
        except KeyError as exc:
            raise AttributeError(name) from exc

    def refresh_from_db(self):
        fresh = get_state()
        self.data, self.snapshot = fresh.data, fresh.snapshot


def get_state():
    record, _ = DeploymentRecord.objects.get_or_create(pk=1, defaults={'state': lambda: json.dumps(_default_data())})
    return DeploymentState(json.loads(record.state), record.state)


def _save(state):
    encoded = json.dumps(state.data, separators=(',', ':'), sort_keys=True)
    if DeploymentRecord.objects.filter(pk=1, state=state.snapshot).update(state=encoded):
        state.snapshot = encoded
        return True
    return False


@lru_cache(maxsize=4)
def _bundled_public_key(base_dir):
    try:
        return (Path(base_dir) / 'LICENSE_PUBLIC_KEY').read_text(encoding='ascii').strip()
    except FileNotFoundError:
        return ''


def _license_verifier():
    key = release_guard.LICENSE_KEY if release_guard.PUBLIC_KEY else settings.DTCALL_LICENSE_PUBLIC_KEY
    if not key and official_base() == OFFICIAL_LICENSE_BASE:
        key = _bundled_public_key(settings.BASE_DIR)
    return Ed25519PublicKey.from_public_bytes(base64.b64decode(key, validate=True))


def _instance_secret(state):
    return _fernet().decrypt(state.instance_key.encode()).decode('ascii')


def _deployment_key(secret):
    seed = hmac.digest(secret.encode('ascii'), b'dtcall-deployment-signing-v2', 'sha256')
    return Ed25519PrivateKey.from_private_bytes(seed)


def _deployment_public_key(key):
    return base64.b64encode(key.public_key().public_bytes_raw()).decode('ascii')


def _license_bound(state):
    return 'publicKey' in (state.license or {}).get('claims', {})


def deployment_proof(state, *, migrate=False):
    secret = _instance_secret(state)
    key = _deployment_key(secret)
    body = {'uuid': state.uuid, 'publicKey': _deployment_public_key(key),
            'instanceKeyHash': hashlib.sha256(secret.encode('ascii')).hexdigest(),
            'issuedAt': now_ms()}
    body['signature'] = base64.urlsafe_b64encode(key.sign(
        b'dtcall-deployment-sync-v2\n' + json.dumps(body, separators=(',', ':')).encode()
    )).decode('ascii').rstrip('=')
    if migrate:
        body['legacyKey'] = secret
    return body


def _verify_signature(signed, expected_uuid, now=None):
    try:
        uuid = UUID(expected_uuid)
        if uuid.version != 4 or str(uuid) != expected_uuid:
            return None
        if not isinstance(signed, dict) or set(signed) != {'claims', 'signature'}:
            return None
        claims = signed['claims']
        value = signed['signature']
        if not isinstance(value, str) or len(value) != 86:
            return None
        signature = base64.b64decode(value + '==', altchars=b'-_', validate=True)
        fields = ('uuid', 'status', 'expiresAt', 'issuedAt', 'revision')
        if isinstance(claims, dict) and 'publicKey' in claims:
            fields += ('publicKey',)
        if isinstance(claims, dict) and 'purpose' in claims:
            fields += ('purpose', 'domain', 'machineCode', 'features')
            if ('publicKey' not in claims or claims['purpose'] not in {'internal', 'commercial'}
                    or not isinstance(claims.get('domain'), str) or not isinstance(claims.get('machineCode'), str)
                    or not isinstance(claims.get('features'), list) or not claims['features']
                    or any(not isinstance(item, str) for item in claims['features'])
                    or len(claims['features']) != len(set(claims['features']))):
                return None
        if not isinstance(claims, dict) or set(claims) != set(fields) or any(type(claims[key]) is not int for key in ('issuedAt', 'expiresAt', 'revision')):
            return None
        if claims['uuid'] != expected_uuid or claims['status'] not in {'active', 'expired', 'revoked'}:
            return None
        if (now is not None and abs(claims['issuedAt'] - now) > CLOCK_SKEW) or claims['issuedAt'] <= 0 or claims['expiresAt'] < 0 or claims['revision'] < 1:
            return None
        canonical = {key: claims[key] for key in fields}
        prefix = b'dtcall-license-v3\n' if 'purpose' in claims else (b'dtcall-license-v2\n' if 'publicKey' in claims else b'dtcall-license-v1\n')
        _license_verifier().verify(signature, prefix + json.dumps(canonical, separators=(',', ':')).encode())
        return claims
    except (AttributeError, KeyError, OSError, TypeError, ValueError, InvalidSignature):
        return None


def accept_license(signed, expected_uuid, *, allow_register=False, require_binding=False, now=None):
    now = int(time.time() * 1000) if now is None else int(now)
    claims = _verify_signature(signed, expected_uuid, now)
    if claims is None or (release_guard.PUBLIC_KEY and 'purpose' not in claims):
        return False
    for _ in range(5):
        state = get_state()
        if (state.uuid and expected_uuid != state.uuid) or (not state.uuid and not allow_register):
            return False
        if 'publicKey' in claims:
            if not _matches_binding(state, claims):
                return False
        elif require_binding or _license_bound(state):
            return False
        if 'purpose' in claims:
            binding = direct_binding(state)
            if claims['domain'] != binding['domain'] or claims['machineCode'] != binding['machineCode']:
                return False
        elif 'purpose' in (state.license or {}).get('claims', {}):
            return False
        previous = (state.license or {}).get('claims', {})
        if (claims['revision'], claims['issuedAt']) <= (previous.get('revision', 0), previous.get('issuedAt', 0)):
            return False
        if 'purpose' in claims:
            state.data.update(deployment_domain=claims['domain'], portable_machine=binding.get('portable', False))
        state.data.update(uuid=expected_uuid, license=signed, direct_license=None, direct_denied=False, last_verified_at=min(now, claims['issuedAt']),
                          highest_clock=max(state.highest_clock, now), license_due=now + VERIFY_INTERVAL)
        if _save(state):
            return True
    return False


def _matches_binding(state, claims):
    try:
        return claims['publicKey'] == _deployment_public_key(_deployment_key(_instance_secret(state)))
    except (InvalidToken, ValueError):
        return False


def accept_bound_license(envelope):
    claims = envelope.get('claims') if isinstance(envelope, dict) else None
    uuid = claims.get('uuid') if isinstance(claims, dict) else None
    return accept_license(envelope, uuid, allow_register=True, require_binding=True)


def license_status(state=None, now=None):
    state = state or get_state()
    now = int(time.time() * 1000) if now is None else int(now)
    if now + CLOCK_SKEW < state.highest_clock:
        return 'clock_rollback'
    effective_now = max(now, state.highest_clock)
    if state.data.get('direct_denied'):
        return 'revoked'
    if release_guard.PUBLIC_KEY and (not state.license or 'purpose' not in state.license.get('claims', {})):
        return 'commercial_required'
    if (not release_guard.PUBLIC_KEY and 'purpose' not in (state.license or {}).get('claims', {})
            and state.data.get('direct_license')):
        try:
            cached = json.loads(_fernet().decrypt(state.data['direct_license'].encode()))
            binding = direct_binding(state)
            if not cached['binding']['domain']:
                binding['domain'] = ''
            if cached['binding'] != binding or cached['claims']['uuid'] != state.uuid:
                return 'invalid_license'
            claims = cached['claims']
            if claims['status'] != 'active':
                return claims['status']
            if claims['expiresAt'] and effective_now >= claims['expiresAt']:
                return 'expired'
            return 'offline_expired' if effective_now >= min(claims['issuedAt'], state.last_verified_at) + TEN_DAYS else 'active'
        except (InvalidToken, KeyError, OSError, TypeError, ValueError):
            return 'invalid_license'
    if state.license:
        claims = _verify_signature(state.license, state.uuid)
        if claims is None or ('publicKey' in claims and not _matches_binding(state, claims)):
            return 'invalid_license'
        if 'purpose' in claims:
            binding = direct_binding(state)
            if claims['domain'] != binding['domain'] or claims['machineCode'] != binding['machineCode']:
                return 'invalid_license'
            # 生产写入与功能授权解耦：business.write 由 writes_allowed() 判定，
            # 其余能力由 require_capability() 判定；此处只识别未授予任何商业能力的异常签发。
            if release_guard.PUBLIC_KEY and (
                    claims['purpose'] != 'commercial'
                    or not any(feature != 'evaluation' for feature in claims['features'])):
                return 'commercial_required'
        if claims['status'] != 'active':
            return claims['status']
        if claims['expiresAt'] and effective_now >= claims['expiresAt']:
            return 'expired'
        if effective_now - min(state.last_verified_at, claims['issuedAt']) >= TEN_DAYS:
            return 'offline_expired'
        return 'active'
    return 'initial_grace' if effective_now - state.initialized_at < TEN_DAYS else 'offline_expired'


@lru_cache(maxsize=1)
def _host_machine_id():
    if os.name == 'nt':
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r'SOFTWARE\Microsoft\Cryptography',
                            0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as key:
            return winreg.QueryValueEx(key, 'MachineGuid')[0]
    for path in ('/etc/machine-id', '/var/lib/dbus/machine-id'):
        try:
            value = Path(path).read_text(encoding='ascii').strip()
        except FileNotFoundError:
            continue
        if re.fullmatch(r'[0-9a-fA-F]{32}', value) and int(value, 16):
            return value
    raise ValueError('缺少稳定机器标识，请设置 DTCALL_MACHINE_ID')


def direct_binding(state):
    domain = state.data.get('deployment_domain', '')
    if 'deployment_domain' not in state.data and state.data.get('direct_license'):
        # Preserve a domain established by the previous release, even without an env override.
        cached = json.loads(_fernet().decrypt(state.data['direct_license'].encode()))
        domain = cached['binding']['domain']
    portable = state.data.get('portable_machine', False)
    identity = 'portable-installation' if portable else settings.DTCALL_MACHINE_ID
    if not identity:
        try:
            identity = _host_machine_id()
        except (OSError, ValueError):
            identity = 'portable-installation'
            portable = True
    code = hmac.digest(_instance_secret(state).encode('ascii'), b'dtcall-machine-v1\0' + identity.encode(), 'sha256').hex()
    binding = {'base': direct_service_base(), 'machineCode': code, 'domain': domain}
    if portable:
        binding['portable'] = True
    return binding


def observe_deployment_domain(state, request):
    if not request.is_secure() or state.data.get('deployment_domain') or '*' in settings.ALLOWED_HOSTS:
        return state
    try:
        host, _ = split_domain_port(request.get_host().lower())
    except (DisallowedHost, ValueError):
        return state
    allowed = {value.lower().rstrip('.') for value in settings.ALLOWED_HOSTS}
    if not DOMAIN.fullmatch(host) or not any(
            host == value.lstrip('.') or (value.startswith('.') and host.endswith(value))
            for value in allowed):
        return state
    state.data.update(deployment_domain=host, license_due=0)
    _save(state)
    return get_state()


def _relay_mac(state, purpose, *values):
    key = hashlib.sha256(_instance_secret(state).encode('ascii')).digest()
    payload = '\n'.join((f'dtcall-relay-{purpose}-v1', *map(str, values))).encode('ascii')
    return hmac.digest(key, payload, 'sha256').hex()


def relay_offer(state, *, force=False):
    now = now_ms()
    if (not state.uuid or not (state.data.get('direct_license') or state.license)
            or (not force and now < state.last_verified_at + VERIFY_INTERVAL
                and license_status(state, now) == 'active')):
        return None
    try:
        binding = direct_binding(state)
        uuid, machine, domain, nonce = state.uuid, binding['machineCode'], binding['domain'], secrets.token_hex(16)
        return {'url': f"{binding['base']}/relay", 'body': {
            'uuid': uuid, 'machineCode': machine, 'domain': domain, 'nonce': nonce, 'issuedAt': now,
            **({'protocolVersion': 3} if release_guard.PUBLIC_KEY else {}),
            'proof': _relay_mac(state, 'request-v3' if release_guard.PUBLIC_KEY else 'request', uuid, machine, domain, nonce, now),
        }}
    except (InvalidToken, KeyError, ValueError):
        return None


def accept_relay(response):
    if isinstance(response, dict) and set(response) == {'claims', 'signature'}:
        return accept_bound_license(response)
    state = get_state()
    try:
        binding = direct_binding(state)
        claims, nonce, proof = response['claims'], response['nonce'], response['proof']
        now = now_ms()
        if (not state.uuid or not state.data.get('direct_license') or not re.fullmatch(r'[0-9a-f]{32}', nonce)
                or not 0 <= now - claims['issuedAt'] <= RELAY_WINDOW):
            return False
        expected = _relay_mac(state, 'response', state.uuid, binding['machineCode'], binding['domain'], nonce,
                              claims['issuedAt'], claims['status'], claims['expiresAt'], claims['revision'])
        return hmac.compare_digest(expected, proof) and accept_direct_license(state, claims, binding, now)
    except (InvalidToken, AttributeError, KeyError, OverflowError, TypeError, ValueError):
        return False


def accept_direct_license(state, claims, binding, now):
    if release_guard.PUBLIC_KEY or 'purpose' in (state.license or {}).get('claims', {}):
        return False
    fields = {'uuid', 'status', 'issuedAt', 'expiresAt', 'revision'}
    if not isinstance(claims, dict) or claims.keys() != fields:
        return False
    uid = UUID(claims['uuid'])
    if (uid.version != 4 or str(uid) != claims['uuid'] or (state.uuid and state.uuid != str(uid))
            or claims['status'] not in {'active', 'expired', 'revoked'}
            or any(type(claims[key]) is not int for key in ('issuedAt', 'expiresAt', 'revision'))
            or abs(claims['issuedAt'] - now) > CLOCK_SKEW or claims['expiresAt'] < 0 or claims['revision'] < 1):
        return False
    previous = state.data.get('direct_license')
    old_domain = ''
    if previous:
        cached = json.loads(_fernet().decrypt(previous.encode()))
        old, old_domain = cached['claims'], cached['binding']['domain']
        if (claims['revision'], claims['issuedAt']) <= (old['revision'], old['issuedAt']):
            return False
    sealed = _fernet().encrypt(json.dumps({'binding': binding, 'claims': claims}).encode()).decode()
    state.data.update(uuid=str(uid), direct_license=sealed, direct_denied=False, license=None,
                      last_verified_at=now, highest_clock=max(state.highest_clock, now), license_due=now + VERIFY_INTERVAL,
                      deployment_domain=binding['domain'], portable_machine=binding.get('portable', False))
    if binding['domain'] and not old_domain:
        state.data.update(telemetry_due=0, reported_at=0)
    return _save(state)


def official_base():
    try:
        base = httpx.URL(settings.DTCALL_LICENSE_URL)
    except httpx.InvalidURL:
        raise ValueError('授权服务地址无效') from None
    if not base.host or (base.scheme != 'https' and not (settings.DEBUG and base.scheme == 'http' and base.host in {'127.0.0.1', 'localhost'})) or base.userinfo or base.query or base.fragment:
        raise ValueError('授权服务必须使用 HTTPS')
    return str(base).rstrip('/')


def verification_endpoint(base):
    return 'verify' if base == OFFICIAL_LICENSE_BASE else 'license'


def direct_service_base():
    if settings.DEBUG:
        try:
            base = official_base()
            if httpx.URL(base).host in {'127.0.0.1', 'localhost'}:
                return base
        except ValueError:
            pass
    return OFFICIAL_LICENSE_BASE


def request_official(endpoint, payload, *, method='POST', headers=None, timeout=10.0):
    with httpx.Client(timeout=httpx.Timeout(timeout, connect=min(5.0, timeout)), follow_redirects=False) as client:
        request_data = {'params': payload} if method == 'GET' else {'json': payload}
        response = client.request(method, f'{direct_service_base()}/{endpoint}', headers=headers, **request_data)
        response.raise_for_status()
        data = response.json()
    if not isinstance(data, dict) or data.get('code') not in (0, 200, 201):
        raise ValueError('官网拒绝部署请求')
    return data.get('data')


def set_telemetry(enabled, *, cli_lock=None):
    for _ in range(5):
        state = get_state()
        was_locked = state.data.get('telemetry_cli_locked', False)
        locked = was_locked if cli_lock is None else cli_lock
        accepted = bool(enabled) and not (settings.TELEMETRY_DISABLED or locked)
        choice = 'accepted' if accepted else 'declined'
        version = CONSENT_VERSION if accepted else ''
        if state.telemetry_choice == choice and was_locked == locked and state.data.get('consent_version', '') == version:
            return state
        state.data.update(telemetry_choice=choice, telemetry_cli_locked=locked, consent_version=version,
                          consent_at=int(time.time() * 1000) if accepted else 0,
                          telemetry_epoch=state.telemetry_epoch + 1, reported_at=0, telemetry_due=0,
                          telemetry_last_error='', telemetry_failures=0,
                          delete_pending=bool(not accepted and state.uuid and state.telemetry_choice == 'accepted') or state.delete_pending)
        if _save(state):
            return state
    raise DatabaseError('并发更改统计选项，请重试')


def _range(count):
    for threshold, label in ((0, '0'), (10, '1-10'), (50, '11-50'), (100, '51-100'),
                             (500, '101-500'), (1000, '501-1000'), (10000, '1001-10000')):
        if count <= threshold:
            return label
    return '10001+'


def statistics(uuid):
    from apps.customer.models import Customer, CustomerOrder
    from apps.department.models import Department
    from apps.system.version_service import get_current_version
    from apps.user.models import Admin

    environment = os.getenv('DTCALL_DEPLOYMENT_ENV', '').strip().lower()
    if environment not in {'docker', 'bare-metal', 'kubernetes', 'other'}:
        environment = 'kubernetes' if os.getenv('KUBERNETES_SERVICE_HOST') else 'docker' if os.path.exists('/.dockerenv') else 'bare-metal'
    logo = ''
    logo_url = SystemConfiguration.objects.filter(key='system_logo', is_active=True).values_list('value', flat=True).first() or ''
    if logo_url:
        try:
            from urllib.parse import urlparse
            parsed = urlparse(logo_url)
            prefix = settings.MEDIA_URL.rstrip('/') + '/system/logo/'
            name = parsed.path.removeprefix(prefix)
            if parsed.scheme or parsed.netloc or not parsed.path.startswith(prefix) or not name or '/' in name or '\\' in name or name in {'.', '..'}:
                raise ValueError('only locally stored logos are eligible')
            from pathlib import Path
            root = Path(settings.MEDIA_ROOT).resolve() / 'system' / 'logo'
            source = (root / name).resolve()
            if source.parent != root or source.stat().st_size > 5_000_000:
                raise ValueError('logo is outside the upload directory or too large')
            with Image.open(source) as image:
                if image.width * image.height > 16_000_000:
                    raise ValueError('logo dimensions too large')
                image.thumbnail((128, 128))
                out = io.BytesIO()
                clean = Image.new('RGBA', image.size)
                clean.paste(image.convert('RGBA'))
                clean.save(out, format='PNG', optimize=True)
                logo = 'data:image/png;base64,' + base64.b64encode(out.getvalue()).decode()
                if len(logo) > 90_000:
                    logo = ''
        except (OSError, ValueError, RuntimeError, SyntaxError, Image.DecompressionBombError):
            pass
    return {
        'uuid': uuid, 'version': get_current_version(), 'environment': environment,
        'departmentCount': Department.objects.count(), 'userRange': _range(Admin.objects.count()),
        'customerRange': _range(Customer.objects.count()), 'orderRange': _range(CustomerOrder.objects.count()),
        'logo': logo,
    }


def sync_license_if_due(state, *, renewal=False, force=False):
    now = now_ms()
    if force or now >= (state.data.get('renewal_check_at', 0) if renewal else state.license_due):
        state.data['renewal_check_at'] = now + 15_000
        state.data['license_due'] = now + RETRY_DELAY
        if _save(state):
            _sync_license(state)
            return get_state()
    return state


def sync_once():
    state = set_telemetry(False) if settings.TELEMETRY_DISABLED else get_state()
    now = now_ms()
    observe_clock(state, now)
    sync_license_if_due(state)

    state = get_state()
    if not state.uuid or now < state.telemetry_due:
        return
    enabled = state.telemetry_choice == 'accepted' and state.data.get('consent_version') == CONSENT_VERSION and not telemetry_forced_off(state)
    if not state.delete_pending and (not enabled or now - state.reported_at < SEVEN_DAYS):
        return
    state.data['telemetry_due'] = now + RETRY_DELAY
    state.data['telemetry_last_attempt_at'] = now
    if not _save(state):
        return
    try:
        key = _instance_secret(state)
        headers = {'Authorization': f'Bearer {key}', 'X-DTCall-Telemetry-Epoch': str(state.telemetry_epoch)}
        if state.delete_pending:
            # Use the prior epoch if the administrator already opted back in.
            if enabled:
                headers['X-DTCall-Telemetry-Epoch'] = str(state.telemetry_epoch - 1)
            request_official('telemetry', {'uuid': state.uuid}, method='DELETE', headers=headers)
            changes = {'delete_pending': False, 'telemetry_due': 0}
        else:
            request_official('telemetry', statistics(state.uuid), headers=headers)
            changes = {'reported_at': now, 'telemetry_due': now + SEVEN_DAYS}
        changes.update(telemetry_last_error='', telemetry_failures=0)
    except (httpx.HTTPError, DatabaseError, InvalidToken, ValueError, OSError) as exc:
        error = f'HTTP_{exc.response.status_code}' if isinstance(exc, httpx.HTTPStatusError) else type(exc).__name__
        failures = min(state.data.get('telemetry_failures', 0) + 1, 9)
        delay = min(RETRY_DELAY * 2 ** (failures - 1), 24 * 60 * 60 * 1000)
        changes = {'telemetry_last_error': error, 'telemetry_failures': failures,
                   'telemetry_due': now + delay - secrets.randbelow(delay // 10)}
        if isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code == 409:
            try:
                conflict = exc.response.json()['data']
                epoch, withdrawn = conflict['serverTelemetryEpoch'], conflict['telemetryWithdrawn']
                if type(epoch) is int and state.telemetry_epoch <= epoch < 2 ** 53 and type(withdrawn) is bool:
                    # A server-side withdrawal must never be undone by an automatic retry.
                    if withdrawn and not state.delete_pending:
                        changes.update(telemetry_choice='declined', consent_version='', consent_at=0,
                                       telemetry_epoch=epoch, reported_at=0, delete_pending=False)
                    else:
                        changes['telemetry_epoch'] = epoch + (2 if state.delete_pending and enabled else 1)
            except (KeyError, TypeError, ValueError):
                pass
        logger.warning('部署统计%s未完成：%s；将自动重试', '删除' if state.delete_pending else '上报', error)
    for _ in range(5):
        current = get_state()
        if ((current.uuid, current.telemetry_epoch) != (state.uuid, state.telemetry_epoch)
                or current.data.get('telemetry_last_attempt_at') != now):
            break
        current.data.update(changes)
        if _save(current):
            break


def _sync_license(state):
    error = 'REJECTED_RESPONSE'
    started = now_ms()
    try:
        binding = direct_binding(state)
        headers = {'Authorization': 'Bearer ' + _instance_secret(state)}
        result = request_official('direct', {'uuid': state.uuid, 'machineCode': binding['machineCode'],
                                             'domain': binding['domain'],
                                             **({'protocolVersion': 3} if release_guard.PUBLIC_KEY else {})}, headers=headers)
        if isinstance(result, dict) and set(result) == {'claims', 'signature'}:
            accepted = accept_bound_license(result)
            if not accepted:
                logger.warning('Official signed license was rejected')
            else:
                error = ''
            return accepted
        if release_guard.PUBLIC_KEY:
            logger.warning('Protected release requires a signed v3 commercial license; legacy response ignored')
            return False
        if not accept_direct_license(state, result, binding, now_ms()):
            logger.warning('部署授权未更新：官网响应身份或时序不匹配；保留本地缓存')
            return False
        error = ''
        return True
    except httpx.HTTPStatusError as exc:
        error = f'HTTP_{exc.response.status_code}'
        if exc.response.status_code == 409:
            state.data['direct_denied'] = True
            _save(state)
        logger.warning('部署授权未同步：官网返回 HTTP %s', exc.response.status_code)
        return False
    except httpx.RequestError:
        error = 'CONNECTION_FAILED'
        logger.warning('部署授权未同步：无法连接官网；保留本地缓存')
        return False
    except InvalidToken:
        error = 'CREDENTIAL_DECRYPTION_FAILED'
        logger.warning('部署授权未同步：无法解密部署凭据；请检查 DJANGO_SECRET_KEY 是否变更')
        return False
    except (KeyError, OSError, TypeError, ValueError, AttributeError):
        error = 'INVALID_RESPONSE_OR_BINDING'
        logger.warning('部署授权未同步：请检查授权地址及官网接口响应；保留本地缓存')
        return False
    finally:
        for _ in range(5):
            current = get_state()
            if current.instance_key != state.instance_key or current.data.get('license_last_attempt_at', 0) > started:
                break
            current.data.update(license_last_attempt_at=started, license_last_error=error)
            if _save(current):
                break


def refresh_license():
    state = get_state()
    return bool(_sync_license(state))


def observe_clock(state, now):
    if now >= state.highest_clock + 60_000:
        state.data['highest_clock'] = now
        return _save(state)
    return True


def start_sync_worker():
    global _worker_pid
    if _worker_pid == os.getpid() or not settings.DTCALL_DEPLOYMENT_WORKER:
        return
    with _sync_lock:
        if _worker_pid == os.getpid():
            return
        _worker_pid = os.getpid()
        threading.Thread(target=_sync_loop, name='dtcall-deployment-sync', daemon=True).start()


def _sync_loop():
    # ponytail: API workers share a DB lease; no separate scheduler service is required.
    while True:
        try:
            close_old_connections()
            try:
                sync_once()
            finally:
                close_old_connections()
        except Exception as exc:
            # Do not log exception details that may contain request or database data.
            logger.warning('部署同步任务异常：%s；下轮继续', type(exc).__name__)
        time.sleep(60)


def require_capability(capability):
    # Local source retains existing development behavior; compiled releases require signed entitlement.
    if not release_guard.PUBLIC_KEY:
        return
    release_guard.verify_runtime(settings.BASE_DIR)
    state = get_state()
    if not observe_clock(state, now_ms()):
        state = get_state()
    if license_status(state) != 'active':
        raise PermissionError('Commercial authorization is required')
    claims = _verify_signature(state.license, state.uuid)
    if not claims or capability not in claims.get('features', []):
        raise PermissionError('License does not grant this capability: ' + capability)
