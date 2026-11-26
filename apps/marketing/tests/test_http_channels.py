import hashlib
import hmac
import json

import requests
from cryptography.fernet import Fernet
from django.core.cache import cache
from django.test import SimpleTestCase

from apps.marketing.channels.base import (
    DeliveryStatus,
    HealthStatus,
    PermanentChannelError,
    RetryableChannelError,
    SendRequest,
)
from apps.marketing.channels.registry import channel_registry
from apps.marketing.channels.sip import SIPChannel
from apps.marketing.channels.sms import SMSChannel
from apps.marketing.channels.wecom import WeComChannel
from apps.marketing.models import ChannelCredential, MarketingJourneyStep
from apps.marketing.services.credentials import CredentialVault


class ProviderResponse:
    def __init__(self, status_code=200, payload=None, headers=None):
        self.status_code = status_code
        self._payload = {} if payload is None else payload
        self.headers = dict(headers or {})

    def json(self):
        return self._payload


class RecordingHTTPClient:
    def __init__(self, *responses):
        self.responses = list(responses)
        self.calls = []

    def request(self, method, url, **kwargs):
        self.calls.append((method, url, kwargs))
        if not self.responses:
            raise AssertionError("unexpected provider request")
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


class ConfigurableHTTPChannelTests(SimpleTestCase):
    def setUp(self):
        cache.clear()
        self.now = 1_720_000_000
        self.vault = CredentialVault(
            keys={1: Fernet.generate_key().decode("ascii")},
            current_version=1,
        )
        self.base_payload = {
            "endpoint": "https://provider.example.com/v1/messages",
            "method": "POST",
            "timeout": 8,
            "headers": {"X-Tenant": "tenant-7"},
            "auth_mode": "header",
            "auth_header": "X-API-Key",
            "auth_value": "provider-secret-key",
            "request_template": {
                "mobile": "{{ recipient }}",
                "content": "{{ text_body }}",
                "request_id": "{{ idempotency_key }}",
                "campaign_id": "{{ metadata.campaign_id }}",
            },
            "response_id_path": "data.message_id",
            "callback_secret": "callback-secret",
            "callback_signature_header": "X-Provider-Signature",
            "callback_timestamp_header": "X-Provider-Timestamp",
            "callback_event_id_path": "event.id",
            "callback_message_id_path": "message.id",
            "callback_status_path": "event.status",
            "status_mapping": {
                "queued": "accepted",
                "sent": "delivered",
                "answered": "delivered",
                "reply": "replied",
                "undeliverable": "bounced",
                "error": "failed",
            },
        }

    def build_channel(
        self,
        adapter_class=SMSChannel,
        *,
        payload=None,
        client=None,
        status=ChannelCredential.Status.LIVE_VERIFIED,
    ):
        channel_name = adapter_class.channel
        credential = ChannelCredential(
            name=f"{adapter_class.adapter_key} 测试通道",
            channel=channel_name,
            provider=adapter_class.adapter_key,
            status=status,
            encrypted_payload=self.vault.encrypt(payload or self.base_payload),
            key_version=1,
        )
        return adapter_class(
            credential=credential,
            vault=self.vault,
            http_client=client or RecordingHTTPClient(),
            clock=lambda: self.now,
        )

    def request(self, **overrides):
        values = {
            "recipient": "13800138000",
            "idempotency_key": "campaign-7:member-11:sms-intro",
            "text_body": "张经理您好",
            "metadata": {"campaign_id": 7},
        }
        values.update(overrides)
        return SendRequest(**values)

    def test_sms_renders_template_and_header_auth_then_extracts_provider_id(self):
        client = RecordingHTTPClient(
            ProviderResponse(payload={"data": {"message_id": "sms-msg-001"}})
        )
        channel = self.build_channel(client=client)

        result = channel.send(self.request())

        method, url, kwargs = client.calls[-1]
        self.assertEqual((method, url), ("POST", self.base_payload["endpoint"]))
        self.assertEqual(kwargs["timeout"], 8)
        self.assertEqual(kwargs["headers"]["X-API-Key"], "provider-secret-key")
        self.assertEqual(kwargs["headers"]["X-Tenant"], "tenant-7")
        self.assertEqual(
            kwargs["json"],
            {
                "mobile": "13800138000",
                "content": "张经理您好",
                "request_id": "campaign-7:member-11:sms-intro",
                "campaign_id": 7,
            },
        )
        self.assertEqual(result.status, DeliveryStatus.ACCEPTED)
        self.assertEqual(result.provider_message_id, "sms-msg-001")
        self.assertNotIn("provider-secret-key", repr(result.safe_response))

    def test_sip_hmac_auth_signs_canonical_request_body(self):
        payload = {
            **self.base_payload,
            "auth_mode": "hmac_sha256",
            "auth_secret": "outbound-hmac-secret",
            "auth_signature_header": "X-Signature",
            "auth_timestamp_header": "X-Timestamp",
        }
        client = RecordingHTTPClient(
            ProviderResponse(payload={"data": {"message_id": "call-001"}})
        )
        channel = self.build_channel(SIPChannel, payload=payload, client=client)

        result = channel.send(
            self.request(
                recipient="021-55556666",
                idempotency_key="campaign-7:member-11:sip-call",
            )
        )

        _, _, kwargs = client.calls[-1]
        canonical = json.dumps(
            kwargs["json"],
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
        expected = hmac.new(
            b"outbound-hmac-secret",
            f"{self.now}.".encode("ascii") + canonical,
            hashlib.sha256,
        ).hexdigest()
        self.assertEqual(kwargs["headers"]["X-Timestamp"], str(self.now))
        self.assertEqual(kwargs["headers"]["X-Signature"], expected)
        self.assertEqual(result.provider_message_id, "call-001")

    def test_callback_signature_maps_status_and_rejects_replay(self):
        channel = self.build_channel(WeComChannel)
        payload = {
            "event": {"id": "event-001", "status": "reply"},
            "message": {"id": "wecom-msg-001"},
            "content": "private reply body",
        }
        body = json.dumps(
            payload,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
        signature = hmac.new(
            b"callback-secret",
            f"{self.now}.".encode("ascii") + body,
            hashlib.sha256,
        ).hexdigest()
        headers = {
            "x-provider-timestamp": str(self.now),
            "x-provider-signature": signature,
        }

        result = channel.parse_webhook(body, headers)

        self.assertEqual(result.provider_event_id, "event-001")
        self.assertEqual(result.provider_message_id, "wecom-msg-001")
        self.assertEqual(result.status, DeliveryStatus.REPLIED)
        self.assertNotIn("private reply body", repr(result.safe_payload))

        with self.assertRaises(PermanentChannelError) as replay:
            channel.parse_webhook(body, headers)
        self.assertEqual(replay.exception.code, "webhook_replay")

    def test_callback_rejects_bad_signature_and_expired_timestamp(self):
        channel = self.build_channel()
        body = b'{"event":{"id":"event-2","status":"sent"},"message":{"id":"m-2"}}'

        with self.assertRaises(PermanentChannelError) as bad_signature:
            channel.parse_webhook(
                body,
                {
                    "X-Provider-Timestamp": str(self.now),
                    "X-Provider-Signature": "bad-signature",
                },
            )
        self.assertEqual(bad_signature.exception.code, "webhook_signature_invalid")

        signature = hmac.new(
            b"callback-secret",
            f"{self.now - 301}.".encode("ascii") + body,
            hashlib.sha256,
        ).hexdigest()
        with self.assertRaises(PermanentChannelError) as expired:
            channel.parse_webhook(
                body,
                {
                    "X-Provider-Timestamp": str(self.now - 301),
                    "X-Provider-Signature": signature,
                },
            )
        self.assertEqual(expired.exception.code, "webhook_timestamp_invalid")

    def test_timeout_and_rate_limit_are_retryable(self):
        timeout_channel = self.build_channel(
            client=RecordingHTTPClient(requests.Timeout("recipient leaked"))
        )
        with self.assertRaises(RetryableChannelError) as timeout:
            timeout_channel.send(self.request())
        self.assertEqual(timeout.exception.code, "provider_timeout")
        self.assertNotIn("recipient leaked", str(timeout.exception))

        limited_channel = self.build_channel(
            client=RecordingHTTPClient(
                ProviderResponse(status_code=429, headers={"Retry-After": "30"})
            )
        )
        with self.assertRaises(RetryableChannelError) as limited:
            limited_channel.send(self.request())
        self.assertEqual(limited.exception.code, "provider_rate_limited")
        self.assertEqual(limited.exception.safe_details["retry_after"], "30")

    def test_provider_redirect_is_rejected_without_forwarding_auth_headers(self):
        client = RecordingHTTPClient(ProviderResponse(status_code=302))
        channel = self.build_channel(client=client)

        with self.assertRaises(PermanentChannelError) as redirected:
            channel.send(self.request())

        self.assertEqual(redirected.exception.code, "provider_request_rejected")
        self.assertFalse(client.calls[-1][2]["allow_redirects"])

    def test_callback_secret_requires_complete_callback_mapping(self):
        payload = {**self.base_payload, "callback_event_id_path": ""}
        channel = self.build_channel(payload=payload)

        result = channel.health_check()

        self.assertEqual(result.status, HealthStatus.FAILED)
        self.assertEqual(
            result.safe_details["error_code"],
            "provider_configuration_invalid",
        )

    def test_invalid_template_and_recipient_rejection_are_permanent(self):
        invalid_payload = {
            **self.base_payload,
            "request_template": {"mobile": "{{ metadata.missing }}"},
        }
        invalid_channel = self.build_channel(payload=invalid_payload)
        with self.assertRaises(PermanentChannelError) as invalid:
            invalid_channel.send(self.request())
        self.assertEqual(invalid.exception.code, "provider_template_invalid")

        rejected_channel = self.build_channel(
            client=RecordingHTTPClient(
                ProviderResponse(
                    status_code=400,
                    payload={"error": "invalid recipient 13800138000"},
                )
            )
        )
        with self.assertRaises(PermanentChannelError) as rejected:
            rejected_channel.send(self.request())
        self.assertEqual(rejected.exception.code, "provider_request_rejected")
        self.assertNotIn("13800138000", str(rejected.exception))

    def test_missing_provider_message_id_never_becomes_accepted(self):
        channel = self.build_channel(
            client=RecordingHTTPClient(ProviderResponse(payload={"data": {}}))
        )

        with self.assertRaises(PermanentChannelError) as raised:
            channel.send(self.request())

        self.assertEqual(raised.exception.code, "provider_response_invalid")

    def test_health_check_is_live_only_with_non_billable_endpoint(self):
        configuration_only = self.build_channel(
            status=ChannelCredential.Status.CONFIGURATION_VALID,
        )
        result = configuration_only.health_check()
        self.assertEqual(result.status, HealthStatus.CONFIGURATION_VALID)
        self.assertFalse(result.safe_details["live_verified"])

        payload = {
            **self.base_payload,
            "healthcheck_endpoint": "https://provider.example.com/v1/account/status",
            "healthcheck_method": "GET",
        }
        client = RecordingHTTPClient(ProviderResponse(payload={"status": "ok"}))
        verified = self.build_channel(payload=payload, client=client)
        result = verified.health_check()
        self.assertEqual(result.status, HealthStatus.LIVE_VERIFIED)
        self.assertEqual(client.calls[-1][0], "GET")

    def test_all_adapters_are_registered_for_their_real_channels(self):
        self.assertIs(channel_registry.get("sms"), SMSChannel)
        self.assertIs(channel_registry.get("sip"), SIPChannel)
        self.assertIs(channel_registry.get("wecom"), WeComChannel)
        self.assertEqual(SMSChannel.channel, MarketingJourneyStep.Channel.SMS)
        self.assertEqual(SIPChannel.channel, MarketingJourneyStep.Channel.SIP)
        self.assertEqual(WeComChannel.channel, MarketingJourneyStep.Channel.WECOM)
