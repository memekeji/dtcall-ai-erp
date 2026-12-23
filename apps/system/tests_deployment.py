import base64
import json
import os
import secrets
import socket
import subprocess
import tempfile
import time
from pathlib import Path
from unittest import skipUnless
from unittest.mock import patch

import httpx
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from django.core.management import call_command
from django.conf import settings
from django.db import connection
from django.test import Client, RequestFactory, TestCase, override_settings
from django.urls import reverse

from apps.system import deployment, release_guard
from apps.system.middleware.deployment_license import DeploymentLicenseMiddleware
from apps.system.models import DeploymentRecord


UUID = 'e0381ee6-f0f7-4279-9322-38aa36fadb55'


@override_settings(DTCALL_DEPLOYMENT_DOMAIN='erp.example.test', DTCALL_MACHINE_ID='test-machine', STORAGES={
    'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
    'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'},
})
class DeploymentTests(TestCase):
    def setUp(self):
        self.now = int(time.time() * 1000)
        self.key = Ed25519PrivateKey.generate()
        public = self.key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
        self.public = base64.b64encode(public).decode()
        config = override_settings(DTCALL_LICENSE_PUBLIC_KEY=self.public,
                                   DTCALL_LICENSE_URL='https://custom.example/deployments', TELEMETRY_DISABLED=False)
        config.enable()
        self.addCleanup(config.disable)
        self.state = deployment.get_state()

    def test_expiration_prompt_places_renewal_in_a_separate_dialog(self):
        from django.template.loader import render_to_string
        from apps.user.models import Admin

        request = RequestFactory().get('/')
        request.user = Admin(pk=1, username='renewal-prompt-admin', is_superuser=True)
        html = render_to_string('config/deployment_prompt.html', {'request': request}, request=request)
        self.assertIn('id="deployment-renewal-open"', html)
        self.assertIn('id="deployment-renewal-dialog"', html)
        self.assertIn('续费后继续使用', html)
        self.assertIn('关闭并继续只读使用', html)
        self.assertNotIn('续期与验证', html)

    def signed(self, issued=None, expires=0, uuid=UUID, revision=1, public_key=None):
        issued = self.now if issued is None else issued
        claims = {'uuid': uuid, 'status': 'expired' if expires and expires <= issued else 'active',
                  'expiresAt': expires, 'issuedAt': issued, 'revision': revision}
        if public_key:
            claims['publicKey'] = public_key
        prefix = b'dtcall-license-v2\n' if public_key else b'dtcall-license-v1\n'
        signature = self.key.sign(prefix + json.dumps(claims, separators=(',', ':')).encode())
        return {'claims': claims, 'signature': base64.urlsafe_b64encode(signature).decode().rstrip('=')}

    def test_first_run_and_verified_offline_cache_both_end_after_ten_days(self):
        self.assertEqual(deployment.license_status(self.state, self.state.initialized_at), 'initial_grace')
        self.assertEqual(deployment.license_status(self.state, self.state.initialized_at + deployment.TEN_DAYS), 'offline_expired')
        self.assertTrue(deployment.accept_license(self.signed(), UUID, allow_register=True, now=self.now))
        self.state.refresh_from_db()
        self.assertEqual(deployment.license_status(self.state, self.now + deployment.TEN_DAYS - 1), 'active')
        self.assertEqual(deployment.license_status(self.state, self.now + deployment.TEN_DAYS), 'offline_expired')

    def test_first_allowed_https_request_records_domain_before_admin_login(self):
        request = RequestFactory().get('/', secure=True, HTTP_HOST='erp.example.test')
        with override_settings(ALLOWED_HOSTS=['erp.example.test']):
            state = deployment.observe_deployment_domain(deployment.get_state(), request)
        self.assertEqual(state.data['deployment_domain'], 'erp.example.test')
        self.assertEqual(state.data['license_due'], 0)

    def test_domain_capture_uses_forwarded_host_and_rejects_untrusted_host(self):
        with override_settings(ALLOWED_HOSTS=['erp.example.test']):
            untrusted = RequestFactory().get('/', secure=True, HTTP_HOST='attacker.example')
            state = deployment.observe_deployment_domain(deployment.get_state(), untrusted)
        self.assertNotIn('deployment_domain', state.data)

        with override_settings(ALLOWED_HOSTS=['.example.test'], USE_X_FORWARDED_HOST=True):
            forwarded = RequestFactory().get('/', secure=True, HTTP_HOST='internal',
                                              HTTP_X_FORWARDED_HOST='erp.example.test')
            state = deployment.observe_deployment_domain(deployment.get_state(), forwarded)
            self.assertEqual(state.data['deployment_domain'], 'erp.example.test')

    def test_middleware_observes_domain_on_login_route(self):
        from django.http import HttpResponse
        from apps.system.middleware.deployment_license import DeploymentLicenseMiddleware

        request = RequestFactory().get('/user/login/', secure=True, HTTP_HOST='erp.example.test')
        with override_settings(DTCALL_DEPLOYMENT_WORKER=True, ALLOWED_HOSTS=['erp.example.test']), \
             patch('apps.system.deployment.start_sync_worker'):
            response = DeploymentLicenseMiddleware(lambda _request: HttpResponse('login'))(request)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(deployment.get_state().data['deployment_domain'], 'erp.example.test')

    def test_bundled_key_is_used_only_for_official_service(self):
        public = settings.DTCALL_LICENSE_PUBLIC_KEY
        with tempfile.TemporaryDirectory() as folder:
            pin = Path(folder) / 'LICENSE_PUBLIC_KEY'
            pin.write_text(public, encoding='ascii')
            with override_settings(BASE_DIR=Path(folder), DTCALL_LICENSE_PUBLIC_KEY='',
                                   DTCALL_LICENSE_URL=deployment.OFFICIAL_LICENSE_BASE):
                self.assertIsNotNone(deployment._verify_signature(self.signed(), UUID))
                with override_settings(DTCALL_LICENSE_URL='https://custom.example/deployments'):
                    self.assertIsNone(deployment._verify_signature(self.signed(), UUID))

    def test_browser_cannot_write_authorization_state(self):
        from apps.user.models import Admin

        Admin.objects.create_superuser(username='relay-admin', password='test-only-password')
        self.client.force_login(Admin.objects.create_user(username='relay-user', password='test-only-password'))
        path = reverse('system:deployment_status')
        with override_settings(DTCALL_LICENSE_URL=deployment.OFFICIAL_LICENSE_BASE, TELEMETRY_DISABLED=True):
            data = self.client.get(path).json()
            self.assertIsNone(data['relay'])
            self.assertEqual(self.client.post(path, self.signed()['claims'], content_type='application/json').status_code, 400)
            self.assertEqual(deployment.get_state().uuid, '')

    @patch('apps.system.deployment_license_views.deployment.request_official')
    def test_expired_deployment_admin_can_load_renewal_plans(self, send):
        from apps.user.models import Admin

        self.assertTrue(deployment.accept_license(self.signed(expires=self.now - 100), UUID, allow_register=True, now=self.now))
        self.client.force_login(Admin.objects.create_superuser(username='renewal-admin', password='test-only-password'))
        send.return_value = [{'id': 'annual', 'name': '年度续费', 'durationDays': 365, 'priceCents': 9900, 'currency': 'CNY'}]
        response = self.client.get(reverse('system:deployment_renewal_plans'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['plans'][0]['id'], 'annual')
        self.assertEqual(send.call_args.args[0], 'payments/plans')
        self.assertEqual(send.call_args.kwargs['method'], 'GET')

    @patch('apps.system.deployment_license_views.deployment.request_official')
    def test_renewal_plans_propagate_official_configuration_reason(self, send):
        from apps.user.models import Admin

        self.assertTrue(deployment.accept_license(self.signed(expires=self.now - 100), UUID, allow_register=True, now=self.now))
        self.client.force_login(Admin.objects.create_superuser(username='renewal-config-admin', password='test-only-password'))
        request = httpx.Request('GET', 'https://www.dtcall.cn/api/public/deployments/payments/plans')
        response = httpx.Response(503, json={'code': 503, 'message': '官网在线续费未启用，请在支付宝收款设置中启用。'}, request=request)
        send.side_effect = httpx.HTTPStatusError('Service Unavailable', request=request, response=response)

        result = self.client.get(reverse('system:deployment_renewal_plans'))

        self.assertEqual(result.status_code, 503)
        self.assertIn('官网在线续费未启用', result.json()['msg'])

    @patch('apps.system.deployment_license_views.deployment.request_official')
    def test_renewal_plans_show_packages_but_prevent_checkout_when_unready(self, send):
        from apps.user.models import Admin

        self.assertTrue(deployment.accept_license(self.signed(expires=self.now - 100), UUID, allow_register=True, now=self.now))
        self.client.force_login(Admin.objects.create_superuser(username='renewal-disabled-admin', password='test-only-password'))
        send.return_value = {
            'plans': [{'id': 'annual', 'name': '年度续费', 'durationDays': 365, 'priceCents': 9900}],
            'checkoutEnabled': False,
            'availabilityMessage': '官网在线续费未启用。',
        }

        result = self.client.get(reverse('system:deployment_renewal_plans'))

        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json()['plans'][0]['id'], 'annual')
        self.assertFalse(result.json()['canPurchase'])
        self.assertIn('未启用', result.json()['availabilityMessage'])

    @override_settings(DTCALL_DEPLOYMENT_WORKER=False)
    def test_expired_deployment_becomes_writable_after_signed_renewal(self):
        from apps.system.middleware.deployment_license import writes_allowed
        from apps.user.models import Admin

        state = deployment.get_state()
        public = deployment._deployment_public_key(deployment._deployment_key(deployment._instance_secret(state)))
        self.assertTrue(deployment.accept_license(self.signed(expires=self.now - 100, public_key=public), UUID,
                                                  allow_register=True, now=self.now))
        self.client.force_login(Admin.objects.create_superuser(username='paid-renewal-admin', password='test-only-password'))
        status_url = reverse('system:deployment_status')
        self.assertFalse(writes_allowed())
        self.assertTrue(self.client.get(status_url).json()['canRenew'])
        new_terms = self.signed(expires=self.now + 86400000, public_key=public, revision=2)
        response = self.client.post(status_url, new_terms, content_type='application/json')
        self.assertEqual(response.json()['status'], 'active')
        self.assertFalse(response.json()['canRenew'])
        self.assertTrue(writes_allowed())

    @override_settings(DTCALL_DEPLOYMENT_WORKER=False)
    def test_manual_website_commercial_grant_can_be_reverified_immediately(self):
        from apps.user.models import Admin
        from apps.system.middleware import deployment_license

        state = deployment.get_state()
        secret = deployment._instance_secret(state)
        binding = deployment.direct_binding(state)
        public_key = deployment._deployment_public_key(deployment._deployment_key(secret))

        def signed(purpose, features, revision):
            now = deployment.now_ms()
            claims = {
                'uuid': UUID, 'status': 'active', 'expiresAt': now + 86_400_000, 'issuedAt': now,
                'revision': revision, 'publicKey': public_key, 'purpose': purpose,
                'domain': binding['domain'], 'machineCode': binding['machineCode'], 'features': features,
            }
            signature = self.key.sign(b'dtcall-license-v3\n' + json.dumps(claims, separators=(',', ':')).encode())
            return {'claims': claims, 'signature': base64.urlsafe_b64encode(signature).decode().rstrip('=')}

        internal = signed('internal', ['evaluation'], 1)
        missing_write = signed('commercial', ['evaluation'], 2)
        commercial = signed('commercial', ['business.write'], 3)
        self.assertTrue(deployment.accept_license(internal, UUID, allow_register=True, require_binding=True))
        self.assertTrue(deployment.accept_bound_license(missing_write))
        with (patch.object(release_guard, 'PUBLIC_KEY', 'protected-runtime'),
              patch.object(release_guard, 'LICENSE_KEY', self.public)):
            self.assertEqual(deployment.license_status(), 'commercial_required')

        def fetch_updated_grant(_state):
            self.assertTrue(deployment.accept_bound_license(commercial))

        self.client.force_login(Admin.objects.create_superuser(username='manual-renewal-admin', password='test-only-password'))
        with (
                patch.object(release_guard, 'PUBLIC_KEY', 'protected-runtime'),
                patch.object(release_guard, 'LICENSE_KEY', self.public),
                patch.object(release_guard, 'verify_runtime'),
                patch.object(deployment_license, 'observe_clock', return_value=True),
                patch.object(deployment_license, 'get_state', side_effect=deployment.get_state),
                patch.object(deployment, '_sync_license', side_effect=fetch_updated_grant),
        ):
            self.assertEqual(deployment.license_status(), 'commercial_required')
            response = self.client.post(reverse('system:deployment_status'), {'refreshRenewal': True}, content_type='application/json')
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json()['status'], 'active')
            self.assertFalse(response.json()['canRenew'])
            self.assertTrue(deployment_license.writes_allowed())

    @override_settings(DTCALL_DEPLOYMENT_WORKER=False)
    @patch('apps.system.deployment._sync_license')
    def test_renewal_refresh_is_admin_only_and_forces_official_verification(self, refresh):
        from apps.user.models import Admin

        self.assertTrue(deployment.accept_license(self.signed(expires=self.now - 100), UUID, allow_register=True, now=self.now))
        url = reverse('system:deployment_status')
        payload = {'refreshRenewal': True}
        self.client.force_login(Admin.objects.create_user(username='renewal-refresh-user', password='test-only-password'))
        self.assertEqual(self.client.post(url, payload, content_type='application/json').status_code, 403)
        refresh.assert_not_called()
        self.client.force_login(Admin.objects.create_superuser(username='renewal-refresh-admin', password='test-only-password'))
        for _ in range(2):
            response = self.client.post(url, payload, content_type='application/json')
            self.assertEqual(response.status_code, 200)
            self.assertTrue(response.json()['verified'])
        self.assertEqual(refresh.call_count, 2)

    @override_settings(DTCALL_DEPLOYMENT_WORKER=False)
    def test_admin_can_immediately_refresh_an_active_cached_authorization(self):
        from apps.user.models import Admin

        self.assertTrue(deployment.accept_license(
            self.signed(expires=self.now + 86_400_000), UUID, allow_register=True, now=self.now,
        ))
        expired_grant = self.signed(expires=self.now - 1, revision=2)

        def refresh(_state):
            return deployment.accept_license(expired_grant, UUID, now=self.now)

        self.client.force_login(Admin.objects.create_superuser(
            username='active-license-refresh-admin', password='test-only-password',
        ))
        with patch('apps.system.deployment._sync_license', side_effect=refresh):
            response = self.client.post(
                reverse('system:deployment_status'), {'refreshAuthorization': True},
                content_type='application/json',
            )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()['verified'])
        self.assertTrue(response.json()['canVerify'])
        self.assertEqual(response.json()['status'], 'expired')

    @override_settings(DTCALL_DEPLOYMENT_WORKER=False)
    def test_unreachable_official_verification_is_not_reported_as_success(self):
        from apps.user.models import Admin

        self.assertTrue(deployment.accept_license(self.signed(), UUID, allow_register=True, now=self.now))
        self.client.force_login(Admin.objects.create_superuser(
            username='offline-license-refresh-admin', password='test-only-password',
        ))
        with patch('apps.system.deployment._sync_license', return_value=False):
            response = self.client.post(
                reverse('system:deployment_status'), {'refreshRenewal': True},
                content_type='application/json',
            )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json()['verified'])
        self.assertEqual(response.json()['status'], 'active')
        self.assertIsNotNone(response.json()['relay'])

    @patch('apps.system.deployment_license_views.deployment.request_official')
    def test_renewal_order_creation_is_superuser_only_and_uses_instance_proof(self, send):
        from apps.user.models import Admin

        self.assertTrue(deployment.accept_license(self.signed(expires=self.now - 100), UUID, allow_register=True, now=self.now))
        order_no = 'DT20261211000000ABCDEF1234567890'
        token = 'A' * 43
        send.return_value = {'orderNo': order_no, 'checkoutUrl': f'https://custom.example/renewal#orderNo={order_no}&token={token}'}
        path = reverse('system:deployment_create_order')
        state = deployment.get_state()
        state.data['deployment_domain'] = 'erp.example.test'
        self.assertTrue(deployment._save(state))
        selection = {'planId': 'annual', 'priceCents': 9900, 'durationDays': 365}
        self.client.force_login(Admin.objects.create_user(username='regular-renewal-user', password='test-only-password'))
        self.assertEqual(self.client.post(path, selection, content_type='application/json').status_code, 403)
        send.assert_not_called()

        self.client.force_login(Admin.objects.create_superuser(username='renewal-admin-2', password='test-only-password'))
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(Admin.objects.get(username='renewal-admin-2'))
        self.assertEqual(csrf_client.post(path, selection, content_type='application/json').status_code, 403)
        response = self.client.post(path, selection, content_type='application/json')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['checkoutUrl'], send.return_value['checkoutUrl'])
        self.assertEqual(send.call_args.args[0], 'orders')
        body = send.call_args.args[1]
        self.assertEqual(body['uuid'], UUID)
        self.assertEqual(body['planId'], 'annual')
        self.assertEqual((body['priceCents'], body['durationDays']), (9900, 365))
        self.assertEqual(body['domain'], 'erp.example.test')
        self.assertRegex(body['machineCode'], r'^[0-9a-f]{64}$')
        self.assertRegex(body['proof'], r'^[0-9a-f]{64}$')
        self.assertEqual(send.call_args.kwargs['headers']['Authorization'].split()[0], 'Bearer')
        send.return_value['checkoutUrl'] = send.return_value['checkoutUrl'].replace('custom.example', 'other.example')
        self.assertEqual(self.client.post(path, selection, content_type='application/json').status_code, 502)

    def test_renewal_cannot_be_rolled_back_and_expiration_beats_offline_cache(self):
        self.assertTrue(deployment.accept_license(self.signed(), UUID, allow_register=True, now=self.now))
        self.assertTrue(deployment.accept_license(self.signed(expires=self.now - 100, revision=2), UUID, now=self.now))
        self.assertFalse(deployment.accept_license(self.signed(issued=self.now + 1000), UUID, now=self.now + 1000))
        self.assertFalse(deployment.accept_license(self.signed(uuid='c59fa4ad-b6aa-41e1-949c-d622a488cc98', revision=3), UUID, now=self.now))
        self.state.refresh_from_db()
        self.assertEqual(deployment.license_status(self.state, self.now - 1000), 'expired')

    @patch('apps.system.deployment.request_official')
    def test_initial_or_rejected_consent_registers_without_a_single_statistic(self, send):
        send.return_value = self.signed()['claims']
        self.assertIsNone(self.state.telemetry_choice)
        deployment.sync_once()
        self.state.refresh_from_db()
        send.assert_called_once()
        self.assertEqual(send.call_args.args[0], 'direct')
        self.assertEqual(set(send.call_args.args[1]), {'uuid', 'machineCode', 'domain'})
        self.assertNotIn(settings.DTCALL_MACHINE_ID, send.call_args.args[1].values())
        self.assertEqual(self.state.uuid, UUID)
        deployment.set_telemetry(False)
        deployment.sync_once()
        self.assertEqual(send.call_count, 1)

    @override_settings(DTCALL_LICENSE_PUBLIC_KEY='')
    @patch('apps.system.deployment.request_official')
    def test_no_public_key_required_and_cache_is_bound_to_machine_and_domain(self, send):
        send.return_value = self.signed()['claims']
        deployment.refresh_license()
        self.assertEqual(send.call_args.args[0], 'direct')
        self.assertEqual(deployment.get_state().uuid, UUID)
        self.assertEqual(deployment.license_status(), 'active')
        self.assertEqual(deployment.license_status(now=self.now + deployment.TEN_DAYS), 'offline_expired')
        with override_settings(DTCALL_MACHINE_ID='other-machine'):
            self.assertEqual(deployment.license_status(), 'invalid_license')
        with override_settings(DTCALL_DEPLOYMENT_DOMAIN='other.example.test'):
            self.assertEqual(deployment.license_status(), 'active')

    @override_settings(DTCALL_MACHINE_ID='', DTCALL_DEPLOYMENT_DOMAIN='', ALLOWED_HOSTS=['*'], DTCALL_DEPLOYMENT_WORKER=True)
    @patch('apps.system.deployment.request_official')
    @patch('apps.system.deployment._host_machine_id', side_effect=ValueError)
    def test_no_domain_or_machine_configuration_blocks_neither_startup_nor_verification(self, host, send):
        from apps.system.middleware.deployment_license import writes_allowed

        self.assertFalse(writes_allowed())
        send.return_value = self.signed()['claims']
        deployment.sync_once()
        self.assertTrue(writes_allowed())
        args = send.call_args.args[1]
        self.assertEqual(args['domain'], '')
        self.assertRegex(args['machineCode'], r'^[a-f0-9]{64}$')
        host.side_effect = None
        host.return_value = 'appeared-later'
        self.assertEqual(deployment.direct_binding(deployment.get_state())['machineCode'], args['machineCode'])

    @override_settings(TELEMETRY_DISABLED=True, DTCALL_LICENSE_URL='https://www.dtcall.cn/api/public/deployments/')
    @patch('apps.system.deployment.request_official')
    def test_official_verification_uses_proxy_safe_route_after_registration(self, send):
        def sign(_path, proof, **kwargs):
            existing = bool(proof['uuid'])
            return self.signed(expires=self.now - 1 if existing else 0, revision=2 if existing else 1)['claims']

        send.side_effect = sign
        deployment.sync_once()
        deployment.refresh_license()
        self.assertEqual([call.args[0] for call in send.call_args_list], ['direct', 'direct'])
        self.assertEqual([call.args[1]['uuid'] for call in send.call_args_list], ['', UUID])
        self.assertTrue(all('legacyKey' not in call.args[1] for call in send.call_args_list))
        self.assertEqual(deployment.get_state().uuid, UUID)
        self.assertEqual(deployment.license_status(), 'expired')

    @patch('apps.system.deployment.request_official')
    @patch('apps.system.deployment.statistics')
    def test_weekly_report_and_withdrawal(self, statistics, send):
        deployment.accept_license(self.signed(), UUID, allow_register=True, now=self.now)
        deployment.set_telemetry(True)
        statistics.return_value = {'uuid': UUID}
        send.return_value = {}
        deployment.sync_once()
        deployment.sync_once()
        statistics.assert_called_once()
        self.assertEqual([call.args[0] for call in send.call_args_list], ['telemetry'])
        deployment.set_telemetry(False)
        self.state.refresh_from_db()
        self.assertTrue(self.state.delete_pending)
        self.assertEqual(self.state.reported_at, 0)
        deployment.sync_once()
        self.assertEqual(send.call_args.args, ('telemetry', {'uuid': UUID}))
        self.assertEqual(send.call_args.kwargs['method'], 'DELETE')
        self.state.refresh_from_db()
        self.assertFalse(self.state.delete_pending)

    @patch('apps.system.deployment.request_official')
    def test_delete_conflict_is_not_an_acknowledgement(self, send):
        deployment.accept_license(self.signed(), UUID, allow_register=True, now=self.now)
        deployment.set_telemetry(True)
        deployment.set_telemetry(False)
        response = httpx.Response(409, request=httpx.Request('DELETE', 'https://www.dtcall.cn/api/public/deployments/telemetry'))
        send.side_effect = httpx.HTTPStatusError('conflict', request=response.request, response=response)
        deployment.sync_once()
        state = deployment.get_state()
        self.assertTrue(state.delete_pending)
        self.assertEqual(state.data['telemetry_last_error'], 'HTTP_409')
        self.assertGreater(state.telemetry_due, self.now)
        send.side_effect = None
        send.return_value = {}
        state.data['telemetry_due'] = 0
        self.assertTrue(deployment._save(state))
        deployment.sync_once()
        self.assertFalse(deployment.get_state().delete_pending)
        self.assertEqual(deployment.get_state().data['telemetry_last_error'], '')

    @patch('apps.system.deployment.request_official')
    def test_epoch_conflict_recovers_without_resurrecting_withdrawn_statistics(self, send):
        deployment.accept_license(self.signed(), UUID, allow_register=True, now=self.now)
        deployment.set_telemetry(True)
        for withdrawn in (False, True):
            state = deployment.get_state()
            epoch = state.telemetry_epoch + 10
            response = httpx.Response(409, request=httpx.Request('POST', 'https://www.dtcall.cn/'),
                                      json={'data': {'serverTelemetryEpoch': epoch, 'telemetryWithdrawn': withdrawn}})
            send.side_effect = httpx.HTTPStatusError('conflict', request=response.request, response=response)
            deployment.sync_once()
            state = deployment.get_state()
            self.assertEqual(state.telemetry_epoch, epoch if withdrawn else epoch + 1)
            self.assertEqual(state.telemetry_choice, 'declined' if withdrawn else 'accepted')
            state.data['telemetry_due'] = 0
            self.assertTrue(deployment._save(state))
        send.reset_mock()
        deployment.sync_once()
        send.assert_not_called()
        deployment.set_telemetry(True)
        self.assertEqual(deployment.get_state().telemetry_epoch, epoch + 1)

    @patch('apps.system.deployment.request_official')
    def test_epoch_rollback_recovers_without_resurrecting_withdrawn_statistics(self, send):
        deployment.accept_license(self.signed(), UUID, allow_register=True, now=self.now)
        deployment.set_telemetry(True)
        state = deployment.get_state()
        state.data['telemetry_epoch'] = 20
        self.assertTrue(deployment._save(state))
        response = httpx.Response(409, request=httpx.Request('POST', 'https://www.dtcall.cn/'),
                                  json={'data': {'serverTelemetryEpoch': 3, 'telemetryWithdrawn': False}})
        send.side_effect = httpx.HTTPStatusError('conflict', request=response.request, response=response)
        deployment.sync_once()
        self.assertEqual(deployment.get_state().telemetry_epoch, 4)
        send.side_effect = None
        send.return_value = {}
        state = deployment.get_state()
        state.data['telemetry_due'] = 0
        self.assertTrue(deployment._save(state))
        deployment.sync_once()
        self.assertEqual(send.call_args.args[0], 'telemetry')
        self.assertEqual(deployment.get_state().data['telemetry_last_error'], '')

        response = httpx.Response(409, request=httpx.Request('POST', 'https://www.dtcall.cn/'),
                                  json={'data': {'serverTelemetryEpoch': 3, 'telemetryWithdrawn': True}})
        send.side_effect = httpx.HTTPStatusError('conflict', request=response.request, response=response)
        state = deployment.get_state()
        state.data.update(telemetry_due=0, reported_at=0)
        self.assertTrue(deployment._save(state))
        deployment.sync_once()
        self.assertEqual(deployment.get_state().telemetry_choice, 'declined')
        self.assertEqual(deployment.get_state().telemetry_epoch, 3)

    def test_direct_service_base_uses_configured_license_url(self):
        for base in (deployment.OFFICIAL_LICENSE_BASE, 'https://private.example/deployments'):
            with override_settings(DTCALL_LICENSE_URL=base, DEBUG=False):
                self.assertEqual(deployment.direct_service_base(), base)
                with patch('apps.system.deployment.httpx.Client') as client:
                    request = client.return_value.__enter__.return_value.request
                    request.return_value = httpx.Response(200, json={'code': 0, 'data': {}},
                                                          request=httpx.Request('POST', f'{base}/telemetry'))
                    deployment.request_official('telemetry', {'uuid': UUID})
                    self.assertEqual(request.call_args.args, ('POST', f'{base}/telemetry'))

    @override_settings(DTCALL_DEPLOYMENT_WORKER=False)
    def test_status_view_exposes_sync_diagnostics_to_superuser_only(self):
        from apps.user.models import Admin

        deployment.accept_license(self.signed(), UUID, allow_register=True, now=self.now)
        state = deployment.get_state()
        state.data.update(telemetry_last_error='HTTP_503', license_last_error='CONNECTION_FAILED')
        self.assertTrue(deployment._save(state))
        path = reverse('system:deployment_status')
        self.client.force_login(Admin.objects.create_user(username='sync-user', password='test-only-password'))
        self.assertNotIn('sync', self.client.get(path).json())
        self.client.force_login(Admin.objects.create_superuser(username='sync-admin', password='test-only-password'))
        sync = self.client.get(path).json()['sync']
        self.assertEqual(sync['telemetry_last_error'], 'HTTP_503')
        self.assertEqual(sync['license_last_error'], 'CONNECTION_FAILED')

    def test_http_delete_conflict_raises_and_does_not_return_success(self):
        response = httpx.Response(409, request=httpx.Request('DELETE', 'https://www.dtcall.cn/'))
        with patch('apps.system.deployment.httpx.Client') as client:
            client.return_value.__enter__.return_value.request.return_value = response
            with self.assertRaises(httpx.HTTPStatusError):
                deployment.request_official('telemetry', {'uuid': UUID}, method='DELETE')
            self.assertEqual(client.call_args.kwargs['timeout'].connect, 5.0)

    def test_sync_worker_survives_unexpected_exception_without_logging_secrets(self):
        with patch('apps.system.deployment.sync_once', side_effect=[RuntimeError('secret-must-not-appear'), None]) as sync:
            with patch('apps.system.deployment.time.sleep', side_effect=[None, InterruptedError]):
                with patch('apps.system.deployment.close_old_connections'):
                    with self.assertLogs(deployment.logger, level='WARNING') as logs:
                        with self.assertRaises(InterruptedError):
                            deployment._sync_loop()
        self.assertEqual(sync.call_count, 2)
        self.assertNotIn('secret-must-not-appear', ''.join(logs.output))

    @patch('apps.system.deployment.request_official')
    def test_previous_consent_does_not_authorize_network_collection(self, send):
        from apps.user.models import Admin

        self.assertTrue(deployment.accept_license(self.signed(), UUID, allow_register=True, now=self.now))
        state = deployment.get_state()
        state.data.update(telemetry_choice='accepted', consent_version='1')
        self.assertTrue(deployment._save(state))
        deployment.sync_once()
        send.assert_not_called()

        self.client.force_login(Admin.objects.create_superuser(username='consent-admin', password='test-only-password'))
        self.assertTrue(self.client.get(reverse('system:deployment_status')).json()['needsChoice'])
        path = reverse('system:deployment_settings')
        self.assertEqual(self.client.post(path, {'action': 'accept', 'consent_version': '1'}).status_code, 400)
        self.assertEqual(self.client.post(path, {'action': 'accept', 'consent_version': deployment.CONSENT_VERSION}).status_code, 302)
        send.return_value = {}
        deployment.sync_once()
        self.assertEqual(set(send.call_args.args[1]), {
            'uuid', 'version', 'environment', 'departmentCount', 'userRange',
            'customerRange', 'orderRange', 'logo',
        })

    def test_invalid_signature_and_old_replay_cannot_extend_access(self):
        signed = self.signed()
        self.assertTrue(deployment.accept_license(signed, UUID, allow_register=True, now=self.now))
        self.assertFalse(deployment.accept_license(signed, UUID, now=self.now + 100))
        self.state.refresh_from_db()
        self.state.license['claims']['expiresAt'] = 999
        self.assertEqual(deployment.license_status(self.state, self.now), 'invalid_license')

    def test_clock_progress_does_not_renew_cache_and_large_rollback_locks(self):
        self.assertTrue(deployment.accept_license(self.signed(), UUID, allow_register=True, now=self.now))
        self.state.refresh_from_db()
        later = self.now + deployment.TEN_DAYS
        self.assertTrue(deployment.observe_clock(self.state, later))
        self.assertEqual(self.state.last_verified_at, self.now)
        self.assertEqual(deployment.license_status(self.state, later), 'offline_expired')
        self.assertEqual(deployment.license_status(self.state, later - deployment.CLOCK_SKEW), 'offline_expired')
        self.assertEqual(deployment.license_status(self.state, later - deployment.CLOCK_SKEW - 1), 'clock_rollback')

    @override_settings(TELEMETRY_DISABLED=True)
    @patch('apps.system.deployment.request_official')
    def test_forced_off_is_persisted_without_disabling_registration(self, send):
        self.assertEqual(deployment.set_telemetry(True).telemetry_choice, 'declined')
        send.return_value = self.signed()['claims']
        deployment.sync_once()
        self.state.refresh_from_db()
        self.assertEqual(self.state.uuid, UUID)
        self.assertEqual(self.state.telemetry_choice, 'declined')

    def test_readonly_preserves_reads_and_blocks_writes(self):
        from django.http import HttpResponse

        deployment.accept_license(self.signed(expires=self.now - 100), UUID, allow_register=True, now=self.now)
        middleware = DeploymentLicenseMiddleware(lambda request: HttpResponse('ok'))
        factory = RequestFactory()
        self.assertEqual(middleware(factory.post('/customer/create/')).status_code, 423)
        self.assertEqual(middleware(factory.get('/customer/')).status_code, 200)
        self.assertEqual(middleware(factory.post('/user/login-submit/')).status_code, 200)

    def test_cli_disable_cannot_be_overridden_by_web_settings(self):
        deployment.set_telemetry(True)
        call_command('telemetry', 'disable')
        self.assertTrue(deployment.telemetry_forced_off())
        self.assertEqual(deployment.set_telemetry(True).telemetry_choice, 'declined')
        call_command('telemetry', 'unlock')
        self.assertFalse(deployment.telemetry_forced_off())
        self.assertEqual(deployment.get_state().telemetry_choice, 'declined')

    def test_explicit_consent_records_the_protocol_version(self):
        state = deployment.set_telemetry(True)
        self.assertEqual(state.data.get('consent_version'), deployment.CONSENT_VERSION)
        self.assertGreater(state.consent_at, 0)
        self.assertEqual(deployment.set_telemetry(False).data.get('consent_version'), '')

    def test_readonly_returns_locked_when_a_get_view_attempts_to_write(self):
        deployment.accept_license(self.signed(expires=self.now - 100), UUID, allow_register=True, now=self.now)

        def mutating_get(request):
            with connection.cursor() as cursor:
                cursor.execute('UPDATE system_deployment_record SET state = %s', ['{}'])

        response = DeploymentLicenseMiddleware(mutating_get)(RequestFactory().get('/home/'))
        self.assertEqual(response.status_code, 423)

    def test_browser_choice_is_pending_and_existing_customer_export_keeps_its_audit(self):
        from apps.crm.models import DataExportAudit
        from apps.user.models import Admin

        admin = Admin.objects.create_superuser(username='deployment-admin', password='not-a-real-password')
        self.client.force_login(admin)
        self.assertTrue(self.client.get(reverse('system:deployment_status')).json()['needsChoice'])
        response = self.client.get(reverse('system:deployment_settings'))
        self.assertContains(response, '启用可选使用统计')
        self.assertContains(response, '即使拒绝或撤回使用统计')
        self.assertContains(response, '公网 IPv4 / IPv6 地址')
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(admin)
        self.assertEqual(csrf_client.post(reverse('system:deployment_settings'), {'action': 'accept'}).status_code, 403)
        self.client.post(reverse('system:deployment_settings'), {'action': 'decline'})
        self.assertFalse(self.client.get(reverse('system:deployment_status')).json()['needsChoice'])
        self.assertTrue(deployment.accept_license(self.signed(expires=self.now - 100), UUID, allow_register=True, now=self.now))
        response = self.client.get(reverse('customer:crm_customer_export'), {'purpose': '只读导出测试'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(DataExportAudit.objects.count(), 1)

    @skipUnless(os.getenv('DTCALL_TEST_SITE_BINARY'), '官网 Go 可执行文件未配置')
    def test_real_website_registration_statistics_expiry_and_renewal_without_keys(self):
        binary = str(Path(os.environ['DTCALL_TEST_SITE_BINARY']).resolve())
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            host, port = sock.getsockname()
        site = f'http://{host}:{port}'
        password = secrets.token_urlsafe(24)
        with tempfile.TemporaryDirectory() as directory:
            storage = Path(directory) / 'storage'
            storage.mkdir()
            env = dict(os.environ, DTCALL_SITE_ADDR=f'{host}:{port}', DTCALL_SITE_MYSQL_DSN='',
                       DTCALL_LICENSE_PRIVATE_KEY='', DTCALL_SITE_STORAGE='json-dev',
                       DTCALL_SITE_DATA_FILE=str(storage / 'official-site.json'))
            (storage / 'official-site.json').write_text(json.dumps({'users': [
                {'id': 1, 'username': 'admin', 'password': password, 'displayName': 'Test Admin', 'role': '系统管理员', 'status': 'active'},
            ]}), encoding='utf-8')
            server = subprocess.Popen([binary], cwd=directory, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            try:
                with httpx.Client(base_url=site, timeout=3, trust_env=False) as client:
                    self._exercise_site(server, client, site, password)
            finally:
                server.terminate()
                server.wait(timeout=5)

    def _exercise_site(self, server, client, site, password):
        for _ in range(80):
            self.assertIsNone(server.poll(), '临时官网提前关闭')
            try:
                login = client.post('/api/admin/auth/login', json={'username': 'admin', 'password': password})
                break
            except httpx.ConnectError:
                time.sleep(0.05)
        else:
            self.fail('临时官网未启动')
        self.assertEqual(login.status_code, 200, login.text)
        auth = {'Authorization': 'Bearer ' + login.json()['data']['token']}
        admin_endpoint = '/api/admin/deployments'
        public_base = f'{site}/api/public/deployments'

        def listed():
            response = client.get(admin_endpoint, headers=auth)
            self.assertEqual(response.status_code, 200, response.text)
            return {row['uuid']: row for row in response.json()['data']}

        with override_settings(DTCALL_LICENSE_URL=public_base, DEBUG=True, DTCALL_LICENSE_PUBLIC_KEY=''):
            from apps.user.models import Admin, Menu, SystemModule
            admin = Admin.objects.create_superuser(username='device-test', password='not-a-real-password')
            self.client.force_login(admin)
            status_url = reverse('system:deployment_status')
            deployment.set_telemetry(False)
            deployment.sync_once()
            uuid = deployment.get_state().uuid
            self.assertTrue(uuid)
            self.assertEqual(deployment.license_status(), 'active')
            rows = listed()
            self.assertEqual(set(rows), {uuid})
            self.assertEqual({key: rows[uuid][key] for key in ('uuid', 'expiresAt', 'status', 'lastReport', 'telemetry')},
                             {'uuid': uuid, 'expiresAt': None, 'status': 'active', 'lastReport': None, 'telemetry': None})
            self.assertTrue(rows[uuid]['firstDetectedAt'])
            self.assertTrue(rows[uuid]['lastLicenseContact'])
            first = deployment.get_state()
            DeploymentRecord.objects.filter(pk=1).delete()
            with override_settings(TELEMETRY_DISABLED=True):
                deployment.sync_once()
            second_uuid = deployment.get_state().uuid
            self.assertTrue(second_uuid)
            self.assertNotEqual(second_uuid, uuid)
            self.assertEqual(set(listed()), {uuid, second_uuid})
            self.assertTrue(all(row['expiresAt'] is None and row['telemetry'] is None for row in listed().values()))
            DeploymentRecord.objects.filter(pk=1).update(state=json.dumps(dict(first.data, uuid='', direct_license=None, license_due=0)))
            deployment.sync_once()
            self.assertEqual(deployment.get_state().uuid, uuid)
            self.assertEqual(set(listed()), {uuid, second_uuid})
            deployment.set_telemetry(True)
            deployment.sync_once()
            self.assertEqual(set(listed()[uuid]['telemetry']), {'uuid', 'version', 'environment', 'departmentCount', 'userRange', 'customerRange', 'orderRange', 'logo'})
            deployment.set_telemetry(False)
            deployment.sync_once()
            self.assertIsNone(listed()[uuid]['telemetry'])
            self.assertEqual(client.put(admin_endpoint, headers=auth, json={'uuid': uuid, 'expiresAt': '2020-01-01T00:00:00Z'}).status_code, 200)
            self.assertEqual(listed()[uuid]['expiresAt'], '2020-01-01T00:00:00Z')
            self.assertIsNone(listed()[second_uuid]['expiresAt'])
            deployment.refresh_license()
            self.assertEqual(deployment.license_status(), 'expired')

            module = SystemModule.objects.create(name='授权测试', code='deployment-test', is_active=True)
            menu = Menu.objects.create(title='测试入口', src='/home/main/', module=module, status=1)
            pin = reverse('home:quick_menu_pin')
            payload = {'menu_id': menu.pk, 'is_pinned': True}
            self.assertEqual(self.client.post(pin, payload, content_type='application/json').status_code, 423)
            self.assertFalse(admin.menu_preferences.filter(menu=menu).exists())
            self.assertEqual(client.put(admin_endpoint, headers=auth, json={'uuid': uuid, 'expiresAt': ''}).status_code, 200)
            state = deployment.get_state()
            state.data.update(last_verified_at=deployment.now_ms() - deployment.VERIFY_INTERVAL - 1, license_due=0)
            self.assertTrue(deployment._save(state))
            with patch('apps.system.deployment.request_official', side_effect=httpx.ConnectError('server offline')):
                with override_settings(DTCALL_DEPLOYMENT_WORKER=True, ALLOWED_HOSTS=['erp.example.test']):
                    status = self.client.get(status_url, secure=True, HTTP_HOST='erp.example.test').json()
                self.assertEqual(status['status'], 'expired')
                self.assertEqual(status['relay']['body']['domain'], 'erp.example.test')
                relay = status['relay']
                self.assertNotIn(deployment._instance_secret(state), json.dumps(relay))
                result = client.post(relay['url'], json=relay['body'], headers={'Origin': 'https://erp.example.test'})
                self.assertEqual(result.status_code, 200, result.text)
                envelope = result.json()['data']
                forged = dict(envelope, proof='0' * 64)
                self.assertEqual(self.client.post(status_url, forged, content_type='application/json').status_code, 400)
                self.assertEqual(self.client.post(status_url, envelope, content_type='application/json').status_code, 200)
                self.assertEqual(self.client.post(status_url, envelope, content_type='application/json').status_code, 400)
            self.assertEqual(self.client.get(status_url).json()['status'], 'active')
            deployment.refresh_license()
            self.assertEqual(self.client.post(pin, payload, content_type='application/json').status_code, 200)
            self.assertTrue(admin.menu_preferences.get(menu=menu).is_pinned)
