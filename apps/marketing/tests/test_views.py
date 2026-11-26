import json
import os
from decimal import Decimal
from unittest.mock import patch

from cryptography.fernet import Fernet
from django.test import TestCase
from django.urls import reverse

from apps.customer.models import Contact, Customer, FollowRecord
from apps.marketing.channels.base import (
    BaseChannelAdapter,
    ChannelCapability,
    HealthCheckResult,
    ProviderResult,
)
from apps.marketing.channels.registry import channel_registry
from apps.marketing.models import (
    ChannelCredential,
    ChannelWebhookEvent,
    DeliveryAttempt,
    MarketingCampaign,
    MarketingJourneyStep,
    OutreachTask,
)
from apps.spider.models import EnterpriseProfile
from apps.user.models import Admin


class ViewTestChannel(BaseChannelAdapter):
    adapter_key = "view-test"
    channel = MarketingJourneyStep.Channel.EMAIL
    capabilities = frozenset(
        {
            ChannelCapability.HEALTH_CHECK,
            ChannelCapability.SEND,
        }
    )

    def health_check(self):
        return HealthCheckResult.live_verified("测试渠道已连通")

    def send(self, request):
        self.require_send_ready(test_send=True)
        return ProviderResult.accepted("view-provider-message-1")

    def parse_webhook(self, payload, headers):
        raise NotImplementedError


try:
    channel_registry.register(ViewTestChannel)
except LookupError:
    pass


class MarketingWorkbenchViewTests(TestCase):
    def setUp(self):
        self.key = Fernet.generate_key().decode("ascii")
        self.user = Admin.objects.create_user(
            username="marketing-admin",
            password="test-only-password",
            is_superuser=True,
            is_staff=True,
        )
        self.client.force_login(self.user)
        self.customer = Customer.objects.create(
            name="上海营销测试有限公司",
            belong_uid=0,
            discard_time=0,
            delete_time=0,
        )
        self.profile = EnterpriseProfile.objects.create(
            customer=self.customer,
            name=self.customer.name,
            marketing_eligible=True,
            completeness=Decimal("0.92"),
            confidence=Decimal("0.9000"),
            industry_name="通用设备制造业",
        )
        self.contact = Contact.objects.create(
            customer=self.customer,
            contact_person="张经理",
            position="采购经理",
            email="buyer@example.com",
            phone="13800138000",
            source_verification_status="verified",
            source_url="https://example.com/contact",
            public_purpose="公开商务合作",
        )

    def post_json(self, name, data, **kwargs):
        return self.client.post(
            reverse(name, kwargs=kwargs or None),
            data=json.dumps(data, ensure_ascii=False),
            content_type="application/json",
        )

    def credential_environment(self):
        return patch.dict(
            os.environ,
            {
                "MARKETING_CREDENTIAL_KEY": self.key,
                "MARKETING_CREDENTIAL_KEY_VERSION": "1",
            },
        )

    def create_verified_credential(self):
        with self.credential_environment():
            response = self.post_json(
                "marketing:credential_list",
                {
                    "name": "测试邮件通道",
                    "channel": "email",
                    "provider": "view-test",
                    "payload": {"api_key": "never-return-this-secret"},
                },
            )
            self.assertEqual(response.status_code, 201)
            credential_id = response.json()["data"]["id"]
            response = self.post_json(
                "marketing:credential_validate",
                {},
                pk=credential_id,
            )
            self.assertEqual(response.status_code, 200)
            return ChannelCredential.objects.get(pk=credential_id)

    def create_campaign(self):
        response = self.post_json(
            "marketing:campaign_list",
            {
                "name": "自动化设备客户首触活动",
                "objective": "预约产品交流",
                "target_definition": {
                    "customer_ids": [self.customer.pk],
                    "channels": ["email"],
                },
                "daily_frequency_limit": 1,
                "total_frequency_limit": 3,
                "steps": [
                    {
                        "key": "email-intro",
                        "position": 1,
                        "channel": "email",
                        "template_subject": "{{ customer_name }}业务交流",
                        "template_body": "{{ contact_name }}您好",
                        "max_attempts": 2,
                    }
                ],
            },
        )
        self.assertEqual(response.status_code, 201)
        return MarketingCampaign.objects.get(pk=response.json()["data"]["id"])

    def test_dashboard_requires_login_and_marketing_permission(self):
        self.client.logout()
        response = self.client.get(reverse("marketing:dashboard"))
        self.assertEqual(response.status_code, 302)

        user = Admin.objects.create_user(
            username="marketing-no-permission",
            password="test-only-password",
        )
        self.client.force_login(user)
        response = self.client.get(reverse("marketing:dashboard"))
        self.assertEqual(response.status_code, 403)

    def test_channel_configuration_uses_structured_form_fields(self):
        response = self.client.get(reverse("marketing:dashboard"))

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'id="credential-payload"')
        self.assertNotContains(response, "加密凭证 JSON")
        self.assertNotContains(response, 'id="credential-provider"')
        self.assertContains(response, 'id="credential-email-fields"')
        self.assertContains(response, 'id="smtp-host"')
        self.assertContains(response, 'id="credential-http-fields"')
        self.assertContains(response, 'id="http-endpoint"')

    def test_credentials_are_encrypted_masked_and_health_checked(self):
        credential = self.create_verified_credential()

        credential.refresh_from_db()
        self.assertNotIn(
            "never-return-this-secret",
            credential.encrypted_payload,
        )
        self.assertEqual(credential.status, "live_verified")
        response = self.client.get(reverse("marketing:credential_list"))
        rendered = response.content.decode("utf-8")
        self.assertNotIn("never-return-this-secret", rendered)
        self.assertIn("****", rendered)

    def test_credential_test_send_records_live_verification(self):
        credential = self.create_verified_credential()

        response = self.post_json(
            "marketing:credential_test_send",
            {
                "recipient": "verification@example.com",
                "subject": "渠道验证",
                "text_body": "这是一条渠道连通性验证消息。",
            },
            pk=credential.pk,
        )

        self.assertEqual(response.status_code, 200, response.content)
        credential.refresh_from_db()
        self.assertIsNotNone(credential.last_live_test_at)
        self.assertEqual(response.json()["data"]["status"], "live_verified")
        self.assertNotIn(
            "verification@example.com",
            response.content.decode("utf-8"),
        )

    def test_campaign_validation_approval_start_pause_and_cancel(self):
        self.create_verified_credential()
        campaign = self.create_campaign()

        for action, expected in (
            ("validate", "ready"),
            ("approve", "approved"),
            ("start", "running"),
            ("pause", "paused"),
            ("cancel", "cancelled"),
        ):
            response = self.post_json(
                "marketing:campaign_action",
                {"action": action},
                pk=campaign.pk,
            )
            self.assertEqual(response.status_code, 200, response.content)
            self.assertEqual(response.json()["data"]["status"], expected)

        self.assertEqual(campaign.audience_snapshots.count(), 1)
        self.assertEqual(
            OutreachTask.objects.filter(campaign=campaign).count(),
            1,
        )

    def test_campaign_creation_defaults_optional_journey_conditions(self):
        campaign = self.create_campaign()

        step = campaign.journey_steps.get()
        self.assertEqual(step.entry_conditions, {})
        self.assertEqual(step.exit_conditions, {})
        self.assertEqual(
            step.failure_policy,
            MarketingJourneyStep.FailurePolicy.RETRY,
        )
        self.assertEqual(step.delay_minutes, 0)
        self.assertTrue(step.is_active)

    def test_dashboard_funnel_uses_real_tasks_and_attempts(self):
        self.create_verified_credential()
        campaign = self.create_campaign()
        for action in ("validate", "approve", "start"):
            self.post_json(
                "marketing:campaign_action",
                {"action": action},
                pk=campaign.pk,
            )

        response = self.client.get(reverse("marketing:dashboard_data"))

        self.assertEqual(response.status_code, 200)
        campaign_row = response.json()["data"]["campaigns"][0]
        self.assertEqual(campaign_row["metrics"]["tasks_total"], 1)
        self.assertEqual(campaign_row["metrics"]["attempts_total"], 0)
        self.assertEqual(campaign_row["metrics"]["scheduled"], 1)

    def test_dashboard_exposes_redacted_delivery_and_webhook_audit_rows(self):
        credential = self.create_verified_credential()
        campaign = self.create_campaign()
        for action in ("validate", "approve", "start"):
            self.post_json(
                "marketing:campaign_action",
                {"action": action},
                pk=campaign.pk,
            )
        task = campaign.outreach_tasks.get()
        DeliveryAttempt.objects.create(
            outreach_task=task,
            credential=credential,
            attempt_number=1,
            status=DeliveryAttempt.Status.FAILED,
            error_code="provider_timeout",
            error_category="retryable",
            error_message="服务商响应超时",
        )
        ChannelWebhookEvent.objects.create(
            credential=credential,
            provider_event_id="event-view-1",
            event_type=ChannelWebhookEvent.EventType.FAILED,
            status=ChannelWebhookEvent.Status.FAILED,
            signature_verified=True,
            payload={"secret": "never-return-webhook-payload"},
            error="回调状态无法关联投递任务",
        )

        response = self.client.get(reverse("marketing:dashboard_data"))

        self.assertEqual(response.status_code, 200)
        data = response.json()["data"]
        self.assertEqual(
            data["delivery_attempts"][0]["error_code"],
            "provider_timeout",
        )
        self.assertEqual(
            data["webhook_events"][0]["provider_event_id"],
            "event-view-1",
        )
        self.assertNotIn("payload", data["webhook_events"][0])
        self.assertNotIn(
            "never-return-webhook-payload", response.content.decode("utf-8")
        )

    def test_legacy_execute_endpoint_never_creates_fake_follow_records(self):
        from apps.customer.views import MarketingRobotService

        before = FollowRecord.objects.count()

        response = self.post_json(
            "customer:marketing_robot_execute",
            {"robot_type": "email_marketing"},
        )

        self.assertEqual(response.status_code, 409)
        self.assertEqual(FollowRecord.objects.count(), before)
        self.assertIn("营销活动", response.json()["msg"])
        direct_result = MarketingRobotService.execute("email_marketing", None)
        self.assertEqual(direct_result["code"], 1)
        self.assertFalse(hasattr(MarketingRobotService, "run_email_marketing"))
        self.assertFalse(hasattr(MarketingRobotService, "run_sms_marketing"))
        self.assertFalse(hasattr(MarketingRobotService, "run_wechat"))
        self.assertEqual(FollowRecord.objects.count(), before)
