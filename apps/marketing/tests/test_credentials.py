import json
import logging
from datetime import timedelta

from cryptography.fernet import Fernet
from django.core.exceptions import ImproperlyConfigured
from django.test import SimpleTestCase, TestCase
from django.utils import timezone

from apps.marketing.channels.base import (
    BaseChannelAdapter,
    ChannelCapability,
    ChannelNotReadyError,
    DeliveryStatus,
    HealthCheckResult,
    PermanentChannelError,
    ProviderResult,
    RetryableChannelError,
    SendRequest,
    WebhookResult,
)
from apps.marketing.channels.registry import ChannelRegistry, RegistryError
from apps.marketing.models import ChannelCredential, MarketingJourneyStep
from apps.marketing.services.credentials import (
    CredentialData,
    CredentialDecryptionError,
    CredentialKeyUnavailable,
    CredentialVault,
    load_credential,
    mask_credential_payload,
    store_credential,
)


class CredentialVaultTests(SimpleTestCase):
    def setUp(self):
        self.key = Fernet.generate_key().decode("ascii")
        self.vault = CredentialVault(keys={1: self.key}, current_version=1)
        self.payload = {
            "host": "smtp.example.com",
            "username": "mailer@example.com",
            "password": "super-secret-password",
            "api_token": "provider-token-value",
        }

    def test_authenticated_encryption_round_trip_uses_random_nonce(self):
        first = self.vault.encrypt(self.payload)
        second = self.vault.encrypt(self.payload)

        self.assertNotEqual(first, second)
        self.assertNotIn("super-secret-password", first)
        self.assertNotIn("provider-token-value", first)
        self.assertEqual(self.vault.decrypt(first).reveal(), self.payload)
        self.assertEqual(self.vault.decrypt(second).reveal(), self.payload)

    def test_ciphertext_tampering_is_rejected(self):
        envelope = json.loads(self.vault.encrypt(self.payload))
        ciphertext = envelope["ciphertext"]
        replacement = "A" if ciphertext[-2] != "A" else "B"
        envelope["ciphertext"] = ciphertext[:-2] + replacement + ciphertext[-1]

        with self.assertRaises(CredentialDecryptionError):
            self.vault.decrypt(json.dumps(envelope))

    def test_key_rotation_can_read_old_ciphertext(self):
        encrypted = self.vault.encrypt(self.payload)
        rotated = CredentialVault(
            keys={
                1: self.key,
                2: Fernet.generate_key().decode("ascii"),
            },
            current_version=2,
        )

        self.assertEqual(rotated.decrypt(encrypted).reveal(), self.payload)
        self.assertEqual(json.loads(rotated.encrypt(self.payload))["key_version"], 2)

    def test_missing_rotation_key_has_explicit_error(self):
        encrypted = self.vault.encrypt(self.payload)
        rotated_without_old_key = CredentialVault(
            keys={2: Fernet.generate_key().decode("ascii")},
            current_version=2,
        )

        with self.assertRaises(CredentialKeyUnavailable):
            rotated_without_old_key.decrypt(encrypted)

    def test_invalid_key_and_missing_environment_are_rejected(self):
        with self.assertRaises(ImproperlyConfigured):
            CredentialVault(keys={1: "not-a-fernet-key"}, current_version=1)
        with self.assertRaises(ImproperlyConfigured):
            CredentialVault.from_environment({})

    def test_previous_keyring_cannot_override_current_write_key(self):
        current_key = Fernet.generate_key().decode("ascii")
        conflicting_old_key = Fernet.generate_key().decode("ascii")
        vault = CredentialVault.from_environment(
            {
                "MARKETING_CREDENTIAL_KEY": current_key,
                "MARKETING_CREDENTIAL_KEY_VERSION": "2",
                "MARKETING_CREDENTIAL_PREVIOUS_KEYS": json.dumps(
                    {"2": conflicting_old_key}
                ),
            }
        )
        current_only = CredentialVault(keys={2: current_key}, current_version=2)

        encrypted = vault.encrypt(self.payload)

        self.assertEqual(current_only.decrypt(encrypted).reveal(), self.payload)

    def test_masked_serialization_is_recursive_and_non_mutating(self):
        nested = {
            "host": "sms.example.com",
            "auth": {
                "password": "very-secret-password",
                "access_key": "AKIDEXAMPLE1234",
            },
            "headers": {"Authorization": "Bearer hidden-token"},
        }

        masked = mask_credential_payload(nested)

        self.assertEqual(masked["host"], "sms.example.com")
        self.assertNotEqual(masked["auth"]["password"], nested["auth"]["password"])
        self.assertTrue(masked["auth"]["password"].startswith("****"))
        self.assertNotIn("hidden-token", json.dumps(masked))
        self.assertEqual(nested["auth"]["password"], "very-secret-password")

    def test_decrypted_data_and_request_repr_do_not_leak_sensitive_values(self):
        data = self.vault.decrypt(self.vault.encrypt(self.payload))
        request = SendRequest(
            recipient="private-recipient@example.com",
            idempotency_key="campaign:member:step",
            subject="业务合作",
            text_body="正文",
        )

        self.assertIsInstance(data, CredentialData)
        self.assertNotIn("super-secret-password", repr(data))
        self.assertNotIn("private-recipient@example.com", repr(request))
        with self.assertLogs("marketing.credentials.test", level="INFO") as logs:
            logging.getLogger("marketing.credentials.test").info("loaded=%r", data)
        self.assertNotIn("super-secret-password", " ".join(logs.output))


class CredentialPersistenceTests(TestCase):
    def setUp(self):
        self.vault = CredentialVault(
            keys={1: Fernet.generate_key().decode("ascii")},
            current_version=1,
        )

    def test_store_credential_persists_only_ciphertext_and_mask(self):
        credential = ChannelCredential.objects.create(
            name="邮件主通道",
            channel=MarketingJourneyStep.Channel.EMAIL,
            provider="smtp",
        )
        payload = {
            "host": "smtp.example.com",
            "username": "mailer@example.com",
            "password": "database-must-not-see-this",
        }

        store_credential(credential, payload, vault=self.vault)
        credential.refresh_from_db()

        self.assertNotIn("database-must-not-see-this", credential.encrypted_payload)
        self.assertNotEqual(
            credential.masked_summary["password"],
            "database-must-not-see-this",
        )
        self.assertEqual(load_credential(credential, vault=self.vault).reveal(), payload)
        self.assertNotIn("database-must-not-see-this", repr(credential))

    def test_changing_credentials_invalidates_previous_live_verification(self):
        verified_at = timezone.now() - timedelta(hours=1)
        credential = ChannelCredential.objects.create(
            name="已验证邮件通道",
            channel=MarketingJourneyStep.Channel.EMAIL,
            provider="smtp",
            status=ChannelCredential.Status.LIVE_VERIFIED,
            encrypted_payload="old-ciphertext",
            last_verified_at=verified_at,
            last_live_test_at=verified_at,
            last_error="old error",
        )

        store_credential(
            credential,
            {"host": "new.smtp.example.com", "password": "new-secret"},
            vault=self.vault,
        )
        credential.refresh_from_db()

        self.assertEqual(
            credential.status,
            ChannelCredential.Status.UNCONFIGURED,
        )
        self.assertIsNone(credential.last_verified_at)
        self.assertIsNone(credential.last_live_test_at)
        self.assertEqual(credential.last_error, "")


class DummyAdapter(BaseChannelAdapter):
    adapter_key = "dummy"
    channel = MarketingJourneyStep.Channel.EMAIL
    capabilities = frozenset(
        {
            ChannelCapability.HEALTH_CHECK,
            ChannelCapability.SEND,
            ChannelCapability.WEBHOOK,
        }
    )

    def health_check(self):
        return HealthCheckResult.configuration_valid("配置有效")

    def send(self, request):
        self.require_send_ready()
        return ProviderResult.accepted("provider-message-001")

    def parse_webhook(self, payload, headers):
        return WebhookResult(
            provider_event_id="event-001",
            provider_message_id="provider-message-001",
            status=DeliveryStatus.DELIVERED,
        )


class ChannelContractTests(TestCase):
    def setUp(self):
        self.registry = ChannelRegistry()
        self.registry.register(DummyAdapter)

    def create_credential(self, **overrides):
        values = {
            "name": "测试邮件通道",
            "channel": MarketingJourneyStep.Channel.EMAIL,
            "provider": "dummy",
            "status": ChannelCredential.Status.CONFIGURATION_VALID,
            "encrypted_payload": "opaque-ciphertext",
        }
        values.update(overrides)
        return ChannelCredential.objects.create(**values)

    def test_registry_rejects_duplicate_adapter_keys(self):
        with self.assertRaises(RegistryError):
            self.registry.register(DummyAdapter)

    def test_channel_without_credentials_or_with_disabled_credentials_is_not_ready(self):
        with self.assertRaises(ChannelNotReadyError):
            self.registry.build("dummy", credential=None)

        disabled = self.create_credential(
            name="禁用通道",
            status=ChannelCredential.Status.DISABLED,
        )
        with self.assertRaises(ChannelNotReadyError):
            self.registry.build("dummy", credential=disabled)

        empty = self.create_credential(name="空凭证通道", encrypted_payload="")
        with self.assertRaises(ChannelNotReadyError):
            self.registry.build("dummy", credential=empty)

    def test_normal_send_requires_live_verification(self):
        credential = self.create_credential()
        adapter = self.registry.build("dummy", credential=credential)
        request = SendRequest(
            recipient="recipient@example.com",
            idempotency_key="campaign:member:step",
            text_body="正文",
        )

        with self.assertRaises(ChannelNotReadyError):
            adapter.send(request)
        adapter.require_send_ready(test_send=True)

        credential.status = ChannelCredential.Status.LIVE_VERIFIED
        credential.save(update_fields={"status"})
        result = self.registry.build("dummy", credential=credential).send(request)
        self.assertEqual(result.status, DeliveryStatus.ACCEPTED)
        self.assertEqual(result.provider_message_id, "provider-message-001")

    def test_provider_result_requires_message_id_for_confirmed_status(self):
        with self.assertRaises(ValueError):
            ProviderResult(
                status=DeliveryStatus.ACCEPTED,
                provider_message_id="",
            )

        failure = ProviderResult.failed(
            error_code="timeout",
            error_message="provider timeout",
            retryable=True,
        )
        self.assertEqual(failure.status, DeliveryStatus.FAILED)
        self.assertTrue(failure.retryable)

    def test_channel_errors_expose_retry_class_without_secret_repr(self):
        retryable = RetryableChannelError("timeout", code="timeout")
        permanent = PermanentChannelError("bad recipient", code="invalid_recipient")

        self.assertTrue(retryable.retryable)
        self.assertFalse(permanent.retryable)
        self.assertEqual(retryable.code, "timeout")
        self.assertEqual(permanent.code, "invalid_recipient")
