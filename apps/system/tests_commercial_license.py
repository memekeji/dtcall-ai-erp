import base64
import json
import time
from unittest.mock import patch

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from django.test import SimpleTestCase, override_settings
from apps.system import deployment, release_guard

UUID = 'e0381ee6-f0f7-4279-9322-38aa36fadb55'


class CommercialLicenseTests(SimpleTestCase):
    def setUp(self):
        self.now = int(time.time() * 1000)
        self.key = Ed25519PrivateKey.generate()
        public = base64.b64encode(self.key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)).decode()
        self.public = public
        config = override_settings(DTCALL_LICENSE_PUBLIC_KEY=public, DTCALL_LICENSE_URL='https://custom.example/deployments', DTCALL_MACHINE_ID='test-machine')
        config.enable()
        self.addCleanup(config.disable)
        self.state = deployment.DeploymentState(dict(uuid=UUID, license=None, highest_clock=self.now,
            initialized_at=self.now, last_verified_at=self.now, license_due=0,
            instance_key=deployment._fernet().encrypt(b'a' * 32).decode(), deployment_domain='erp.example.test'), '')

    def signed(self, purpose='commercial', **changes):
        claims = dict(uuid=UUID, status='active', expiresAt=self.now + 86400000, issuedAt=self.now, revision=1,
                      publicKey=deployment._deployment_public_key(deployment._deployment_key('a' * 32)),
                      purpose=purpose, domain='erp.example.test', machineCode=deployment.direct_binding(self.state)['machineCode'],
                      features=['business.write', 'acquisition', 'knowledge', 'ai.execute'])
        claims.update(changes)
        prefix = b'dtcall-license-v3\n'
        signature = self.key.sign(prefix + json.dumps(claims, separators=(',', ':')).encode())
        return {'claims': claims, 'signature': base64.urlsafe_b64encode(signature).decode().rstrip('=')}

    def test_go_python_shared_signature_vector(self):
        signed = json.loads("{\"claims\":{\"uuid\":\"e0381ee6-f0f7-4279-9322-38aa36fadb55\",\"status\":\"active\",\"expiresAt\":1900000000000,\"issuedAt\":1800000000000,\"revision\":3,\"publicKey\":\"JAlXVhQHIYcyLeZtJl9c6hJ/GvxyNseeAFgjGR8++qE=\",\"purpose\":\"commercial\",\"domain\":\"erp.example.test\",\"machineCode\":\"bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb\",\"features\":[\"business.write\",\"acquisition\"]},\"signature\":\"mmIKD-ioTLWoGa2ia5R_WX2DmZZPqmZTuoxoh-Ix6bNeghINLJ6kZ-hKPxK1da3ScZw76WGTko1SU6nb780NAg\"}")
        with override_settings(DTCALL_LICENSE_PUBLIC_KEY="rwaj4ykXFOTzVsGcmxXNGVHsbmZiqne+B1R/KJODNB0="):
            self.assertIsNotNone(deployment._verify_signature(signed, UUID))

    def test_v3_is_bound_and_tampering_fails(self):
        signed = self.signed()
        self.assertIsNotNone(deployment._verify_signature(signed, UUID, self.now))
        self.state.data['license'] = signed
        self.assertEqual(deployment.license_status(self.state, self.now), 'active')
        signed['claims']['purpose'] = 'internal'
        self.assertEqual(deployment.license_status(self.state, self.now), 'invalid_license')

    def test_release_rejects_missing_legacy_and_internal_authorization(self):
        with patch.object(release_guard, 'PUBLIC_KEY', 'protected-runtime'), patch.object(release_guard, 'LICENSE_KEY', self.public):
            self.assertNotEqual(deployment.license_status(self.state, self.now), 'active')
            self.state.data['license'] = self.signed('internal')
            self.assertEqual(deployment.license_status(self.state, self.now), 'commercial_required')
            self.state.data['license'] = self.signed()
            self.assertEqual(deployment.license_status(self.state, self.now), 'active')
            self.state.data['deployment_domain'] = 'different.example.test'
            self.assertEqual(deployment.license_status(self.state, self.now), 'invalid_license')

    def test_development_accepts_internal_and_release_fails_on_claim_errors(self):
        self.state.data['license'] = self.signed('internal')
        self.assertEqual(deployment.license_status(self.state, self.now), 'active')
        for changes in (dict(expiresAt=self.now - 1), dict(machineCode='bad'), dict(features=[]), dict(status='revoked')):
            with self.subTest(changes=changes):
                self.state.data['license'] = self.signed(**changes)
                self.assertNotEqual(deployment.license_status(self.state, self.now), 'active')

    def test_legacy_cache_cannot_mask_revoked_signed_commercial_license(self):
        self.state.data['license'] = self.signed(status='revoked')
        cached = {'binding': deployment.direct_binding(self.state), 'claims': {
            'uuid': UUID, 'status': 'active', 'expiresAt': 0,
            'issuedAt': self.now, 'revision': 100}}
        self.state.data['direct_license'] = deployment._fernet().encrypt(json.dumps(cached).encode()).decode()
        with patch.object(release_guard, 'PUBLIC_KEY', 'protected'), patch.object(release_guard, 'LICENSE_KEY', self.public):
            self.assertEqual(deployment.license_status(self.state, self.now), 'revoked')

    def test_feature_grants_are_independent_from_production_write_access(self):
        from apps.system.middleware import deployment_license

        with patch.object(release_guard, 'PUBLIC_KEY', 'protected'), patch.object(release_guard, 'LICENSE_KEY', self.public):
            self.state.data['license'] = self.signed(features=['acquisition'])
            self.assertEqual(deployment.license_status(self.state, self.now), 'active')
            with patch.object(deployment_license, 'get_state', return_value=self.state),                  patch.object(deployment_license, 'observe_clock', return_value=True),                  patch.object(release_guard, 'verify_runtime'):
                self.assertFalse(deployment_license.writes_allowed())

            self.state.data['license'] = self.signed(features=['business.write', 'acquisition'])
            self.assertEqual(deployment.license_status(self.state, self.now), 'active')
            with patch.object(deployment_license, 'get_state', return_value=self.state),                  patch.object(deployment_license, 'observe_clock', return_value=True),                  patch.object(release_guard, 'verify_runtime'):
                self.assertTrue(deployment_license.writes_allowed())

    def test_workers_do_not_claim_tasks_when_permission_is_denied(self):
        from apps.spider.services.orchestrator import AcquisitionWorker
        from apps.ai.services.knowledge_ingestion import KnowledgeIndexWorker
        from apps.ai.services.action_gateway import AIActionGateway
        with patch('apps.system.deployment.require_capability', side_effect=PermissionError('locked'), create=True):
            with self.assertRaises(PermissionError):
                AcquisitionWorker(worker_id='test').run_once()
            with self.assertRaises(PermissionError):
                KnowledgeIndexWorker().run_once('test')
            with self.assertRaises(PermissionError):
                AIActionGateway().execute_confirmed_action(None, None)
