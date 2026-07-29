import json
from datetime import timedelta
from io import StringIO

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase
from django.utils import timezone

from apps.marketing.models import ChannelCredential, ChannelWebhookEvent


class MarketingOperationsTests(TestCase):
    def setUp(self):
        self.credential = ChannelCredential.objects.create(
            name="生产邮件通道",
            channel="email",
            provider="smtp",
            status=ChannelCredential.Status.CONFIGURATION_VALID,
            encrypted_payload="never-print-encrypted-secret",
            masked_summary={"password": "****"},
        )

    def test_readiness_is_redacted_and_required_channel_must_be_live(self):
        output = StringIO()

        call_command("check_marketing_readiness", "--json", stdout=output)

        rendered = output.getvalue()
        report = json.loads(rendered)
        self.assertNotIn("never-print-encrypted-secret", rendered)
        self.assertEqual(
            report["components"]["channels"]["email"]["status"],
            "degraded",
        )
        with self.assertRaises(CommandError):
            call_command(
                "check_marketing_readiness",
                "--require",
                "email",
                stdout=StringIO(),
            )

    def test_purge_webhook_payloads_preserves_audit_summary(self):
        created_at = timezone.now() - timedelta(days=40)
        event = ChannelWebhookEvent.objects.create(
            credential=self.credential,
            provider_event_id="provider-event-1",
            provider_message_id="provider-message-1",
            event_type=ChannelWebhookEvent.EventType.FAILED,
            status=ChannelWebhookEvent.Status.FAILED,
            signature_verified=True,
            payload={"recipient": "secret@example.com", "token": "secret"},
            error="无法关联投递任务",
            processed_at=created_at,
        )
        ChannelWebhookEvent.objects.filter(pk=event.pk).update(
            created_at=created_at,
        )

        call_command("purge_marketing_payloads", "--days", "30")

        event.refresh_from_db()
        self.assertEqual(event.payload, {})
        self.assertEqual(event.provider_event_id, "provider-event-1")
        self.assertEqual(event.provider_message_id, "provider-message-1")
        self.assertEqual(event.status, ChannelWebhookEvent.Status.FAILED)
        self.assertTrue(event.signature_verified)
        self.assertEqual(event.error, "无法关联投递任务")
