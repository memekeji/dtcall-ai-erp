from unittest.mock import Mock, patch

from django.test import SimpleTestCase

from apps.customer.crm.channel_registry import build_channel
from apps.customer.crm.channels import mask_secret


class CRMChannelTests(SimpleTestCase):
    def test_readiness_and_credentials_are_masked(self):
        disabled = build_channel('sms', {'enabled': False})
        blocked = build_channel('sms', {'enabled': True, 'url': 'https://gateway.local'})
        ready = build_channel('sms', {'enabled': True, 'url': 'https://gateway.local', 'secret': 'secret-value'})
        self.assertEqual(disabled.readiness()['state'], 'disabled')
        self.assertEqual(blocked.readiness()['state'], 'blocked')
        self.assertEqual(ready.readiness()['state'], 'ready')
        self.assertNotIn('secret-value', str(ready.public_config()))
        self.assertEqual(mask_secret('abcdef'), '**cdef')

    @patch('apps.customer.crm.channels.requests.post')
    def test_signed_http_requires_provider_evidence(self, post):
        response = Mock()
        response.raise_for_status.return_value = None
        response.json.return_value = {'ok': True}
        post.return_value = response
        channel = build_channel('wecom', {'enabled': True, 'url': 'https://gateway.local', 'secret': 'secret'})
        result = channel.send({'recipient': 'u1', 'content': 'hello'})
        self.assertFalse(result.success)
        self.assertEqual(result.status, 'unconfirmed')
        response.json.return_value = {'provider_id': 'provider-1'}
        self.assertTrue(channel.send({'recipient': 'u1'}).success)

    @patch('apps.customer.crm.channels.requests.post')
    def test_timeout_is_retryable_and_callback_signature_is_verified(self, post):
        import requests
        post.side_effect = requests.Timeout()
        channel = build_channel('webhook', {'enabled': True, 'url': 'https://gateway.local', 'secret': 'secret'})
        self.assertTrue(channel.send({'event': 'test'}).retryable)
        import hashlib, hmac
        body = b'{}'
        signature = hmac.new(b'secret', body, hashlib.sha256).hexdigest()
        self.assertTrue(channel.verify_callback(body, signature))

    def test_empty_email_recipient_is_suppressed(self):
        channel = build_channel('email', {'enabled': True, 'host': 'smtp.local', 'port': 25, 'sender': 'crm@local'})
        result = channel.send(recipient='', subject='x', content='x')
        self.assertEqual(result.status, 'suppressed')
