from datetime import datetime, timedelta, timezone as datetime_timezone
from decimal import Decimal
from unittest.mock import patch

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.utils import timezone

from apps.customer.models import Contact, Customer
from apps.marketing.channels.base import (
    BaseChannelAdapter,
    HealthCheckResult,
    ProviderResult,
    RetryableChannelError,
)
from apps.marketing.channels.registry import channel_registry
from apps.marketing.models import (
    AudienceMember,
    AudienceSnapshot,
    ChannelCredential,
    DeliveryAttempt,
    MarketingCampaign,
    MarketingJourneyStep,
    OutreachTask,
    SuppressionEntry,
)
from apps.marketing.services.audience import build_audience_snapshot
from apps.marketing.services.journey import (
    campaign_metrics,
    materialize_campaign_tasks,
    start_campaign,
)
from apps.marketing.services.policy import (
    enforce_campaign_guardrails,
    evaluate_send_policy,
    record_positive_reply,
    record_unsubscribe,
)
from apps.marketing.services.worker import MarketingWorker, claim_next_task
from apps.spider.models import EnterpriseProfile
from apps.user.models import Admin


class WorkerTestChannel(BaseChannelAdapter):
    adapter_key = "worker-test"
    channel = MarketingJourneyStep.Channel.EMAIL
    outcomes = []
    requests = []

    def health_check(self):
        return HealthCheckResult.live_verified("test provider ready")

    def send(self, request):
        self.require_send_ready()
        type(self).requests.append(request)
        outcome = type(self).outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    def parse_webhook(self, payload, headers):
        raise NotImplementedError


try:
    channel_registry.register(WorkerTestChannel)
except LookupError:
    pass


class MarketingJourneyTests(TestCase):
    def setUp(self):
        WorkerTestChannel.outcomes = []
        WorkerTestChannel.requests = []
        self.user = Admin.objects.create_user(
            username="journey-owner",
            password="test-only-password",
        )
        self.customer = Customer.objects.create(
            name="上海合格制造有限公司",
            belong_uid=0,
            discard_time=0,
            delete_time=0,
        )
        self.profile = EnterpriseProfile.objects.create(
            customer=self.customer,
            name=self.customer.name,
            unified_credit_code="91310000MA1TEST001",
            marketing_eligible=True,
            completeness=Decimal("0.95"),
            confidence=Decimal("0.9000"),
            industry_name="通用设备制造业",
            operating_address="上海市浦东新区",
        )
        self.contact = Contact.objects.create(
            customer=self.customer,
            contact_person="张经理",
            position="采购经理",
            phone="13800138000",
            email="buyer@example.com",
            source_verification_status="verified",
            source_url="https://example.com/contact",
            public_purpose="采购业务联系",
        )
        self.campaign = MarketingCampaign.objects.create(
            name="华东设备营销",
            objective="触达制造业采购负责人",
            owner=self.user,
            target_definition={
                "channels": ["email"],
                "industries": ["通用设备制造业"],
            },
        )
        self.step = MarketingJourneyStep.objects.create(
            campaign=self.campaign,
            key="intro-email",
            position=1,
            channel=MarketingJourneyStep.Channel.EMAIL,
            template_subject="{{ customer_name }}业务沟通",
            template_body="{{ contact_name }}您好",
            max_attempts=3,
        )
        self.credential = ChannelCredential.objects.create(
            name="Worker 测试邮件通道",
            channel=MarketingJourneyStep.Channel.EMAIL,
            provider=WorkerTestChannel.adapter_key,
            status=ChannelCredential.Status.LIVE_VERIFIED,
            encrypted_payload="opaque-test-credential",
        )

    def approve_campaign(self, campaign=None):
        campaign = campaign or self.campaign
        campaign.transition_to(MarketingCampaign.Status.VALIDATING)
        campaign.transition_to(MarketingCampaign.Status.READY)
        campaign.transition_to(MarketingCampaign.Status.APPROVED, actor=self.user)
        return campaign

    def running_campaign_with_task(self, *, now=None):
        now = now or timezone.now()
        snapshot = build_audience_snapshot(self.campaign, actor=self.user)
        self.approve_campaign()
        start_campaign(self.campaign, now=now)
        task = OutreachTask.objects.get(campaign=self.campaign)
        return snapshot, task

    def test_audience_uses_only_qualified_public_pool_and_freezes_evidence(self):
        private_customer = Customer.objects.create(
            name="已分配客户",
            belong_uid=self.user.pk,
        )
        EnterpriseProfile.objects.create(
            customer=private_customer,
            name=private_customer.name,
            marketing_eligible=True,
            completeness=Decimal("1.00"),
        )
        Contact.objects.create(
            customer=private_customer,
            contact_person="李经理",
            email="private@example.com",
            source_verification_status="verified",
            source_url="https://private.example.com/contact",
            public_purpose="业务联系",
        )
        unqualified = Customer.objects.create(name="未达标准客户", belong_uid=0)
        EnterpriseProfile.objects.create(
            customer=unqualified,
            name=unqualified.name,
            marketing_eligible=False,
            completeness=Decimal("0.50"),
        )
        Contact.objects.create(
            customer=unqualified,
            email="unqualified@example.com",
            source_verification_status="verified",
            source_url="https://unqualified.example.com/contact",
            public_purpose="业务联系",
        )

        snapshot = build_audience_snapshot(self.campaign, actor=self.user)

        self.assertEqual(snapshot.status, AudienceSnapshot.Status.FROZEN)
        self.assertEqual(snapshot.member_count, 1)
        member = snapshot.members.get()
        self.assertEqual(member.customer, self.customer)
        self.assertEqual(member.destination, "buyer@example.com")
        self.assertEqual(member.contact_name, "张经理")
        self.assertEqual(member.qualification_evidence["profile_id"], self.profile.pk)
        self.assertEqual(member.qualification_evidence["marketing_eligible"], True)

    def test_start_requires_approved_campaign_and_task_creation_is_idempotent(self):
        build_audience_snapshot(self.campaign, actor=self.user)

        with self.assertRaises(ValidationError):
            start_campaign(self.campaign)

        self.approve_campaign()
        first_count = start_campaign(self.campaign)
        second_count = materialize_campaign_tasks(self.campaign)

        self.campaign.refresh_from_db()
        self.assertEqual(self.campaign.status, MarketingCampaign.Status.RUNNING)
        self.assertEqual(first_count, 1)
        self.assertEqual(second_count, 0)
        self.assertEqual(OutreachTask.objects.filter(campaign=self.campaign).count(), 1)

    def test_approved_campaign_cannot_replace_its_reviewed_audience(self):
        self.approve_campaign()

        with self.assertRaises(ValidationError):
            build_audience_snapshot(self.campaign, actor=self.user)

    def test_policy_blocks_suppression_quiet_hours_and_frequency(self):
        local_quiet_time = datetime(
            2026,
            7,
            22,
            22,
            30,
            tzinfo=datetime_timezone(timedelta(hours=8)),
        ).astimezone(datetime_timezone.utc)
        self.campaign.quiet_hours_start = datetime(2026, 1, 1, 22, 0).time()
        self.campaign.quiet_hours_end = datetime(2026, 1, 2, 8, 0).time()
        self.campaign.save(update_fields={"quiet_hours_start", "quiet_hours_end"})
        _, task = self.running_campaign_with_task(now=local_quiet_time)

        quiet = evaluate_send_policy(task, at=local_quiet_time)
        self.assertFalse(quiet.allowed)
        self.assertEqual(quiet.code, "quiet_hours")
        self.assertIsNotNone(quiet.retry_at)

        self.campaign.quiet_hours_start = None
        self.campaign.quiet_hours_end = None
        self.campaign.save(update_fields={"quiet_hours_start", "quiet_hours_end"})
        SuppressionEntry.create_for(
            identifier=task.audience_member.destination,
            identifier_type=SuppressionEntry.IdentifierType.EMAIL,
            reason=SuppressionEntry.Reason.DO_NOT_CONTACT,
        )
        suppressed = evaluate_send_policy(task, at=timezone.now())
        self.assertFalse(suppressed.allowed)
        self.assertEqual(suppressed.code, "suppressed")

        SuppressionEntry.objects.all().delete()
        task.status = OutreachTask.Status.ACCEPTED
        task.provider_message_id = "prior-message"
        task.save(update_fields={"status", "provider_message_id", "updated_at"})
        second_step = MarketingJourneyStep.objects.create(
            campaign=self.campaign,
            key="follow-up",
            position=2,
            channel=MarketingJourneyStep.Channel.EMAIL,
            template_body="再次问候",
        )
        second = OutreachTask.objects.create(
            campaign=self.campaign,
            audience_member=task.audience_member,
            journey_step=second_step,
            idempotency_key="frequency-second-task",
        )
        limited = evaluate_send_policy(second, at=timezone.now())
        self.assertFalse(limited.allowed)
        self.assertEqual(limited.code, "daily_frequency_limit")

    def test_worker_persists_real_attempt_and_provider_identity(self):
        _, task = self.running_campaign_with_task()
        WorkerTestChannel.outcomes = [ProviderResult.accepted("provider-msg-001")]
        worker = MarketingWorker(worker_id="worker-one")

        processed = worker.run_once()

        task.refresh_from_db()
        attempt = task.delivery_attempts.get()
        self.assertTrue(processed)
        self.assertEqual(task.status, OutreachTask.Status.ACCEPTED)
        self.assertEqual(task.provider_message_id, "provider-msg-001")
        self.assertEqual(attempt.status, DeliveryAttempt.Status.ACCEPTED)
        self.assertEqual(attempt.provider_message_id, "provider-msg-001")
        self.assertEqual(attempt.credential, self.credential)
        self.assertEqual(len(attempt.request_digest), 64)
        self.assertNotIn("buyer@example.com", str(attempt.request_summary))
        self.assertEqual(WorkerTestChannel.requests[0].subject, "上海合格制造有限公司业务沟通")

    def test_retryable_failure_reschedules_then_accepts_without_duplicate_attempt(self):
        _, task = self.running_campaign_with_task()
        WorkerTestChannel.outcomes = [
            RetryableChannelError("temporary", code="provider_timeout"),
            ProviderResult.accepted("provider-msg-after-retry"),
        ]
        first_now = timezone.now()
        worker = MarketingWorker(
            worker_id="retry-worker",
            clock=lambda: first_now,
            random_source=lambda: 0,
        )

        self.assertTrue(worker.run_once())
        task.refresh_from_db()
        self.assertEqual(task.status, OutreachTask.Status.SCHEDULED)
        self.assertEqual(task.delivery_attempts.count(), 1)
        self.assertGreater(task.next_attempt_at, first_now)

        second_now = task.next_attempt_at + timedelta(seconds=1)
        worker = MarketingWorker(
            worker_id="retry-worker",
            clock=lambda: second_now,
            random_source=lambda: 0,
        )
        self.assertTrue(worker.run_once())

        task.refresh_from_db()
        self.assertEqual(task.status, OutreachTask.Status.ACCEPTED)
        self.assertEqual(task.delivery_attempts.count(), 2)
        self.assertEqual(
            list(task.delivery_attempts.order_by("attempt_number").values_list("status", flat=True)),
            [DeliveryAttempt.Status.FAILED, DeliveryAttempt.Status.ACCEPTED],
        )

    def test_accepted_attempt_is_reconciled_without_resending_after_state_race(self):
        _, task = self.running_campaign_with_task()
        WorkerTestChannel.outcomes = [ProviderResult.accepted("race-message-001")]
        worker = MarketingWorker(worker_id="race-worker")

        with patch.object(
            OutreachTask,
            "transition_to",
            side_effect=ValidationError({"status": "simulated race"}),
        ):
            self.assertTrue(worker.run_once())

        task.refresh_from_db()
        attempt = task.delivery_attempts.get()
        self.assertEqual(task.status, OutreachTask.Status.SENDING)
        self.assertEqual(attempt.status, DeliveryAttempt.Status.ACCEPTED)
        self.assertEqual(attempt.provider_message_id, "race-message-001")
        self.assertEqual(len(WorkerTestChannel.requests), 1)

        recovered = MarketingWorker(worker_id="reconcile-worker")
        self.assertTrue(recovered.run_once())
        task.refresh_from_db()
        self.assertEqual(task.status, OutreachTask.Status.ACCEPTED)
        self.assertEqual(task.delivery_attempts.count(), 1)
        self.assertEqual(len(WorkerTestChannel.requests), 1)

    def test_positive_reply_and_unsubscribe_stop_future_automation(self):
        _, task = self.running_campaign_with_task()
        second_step = MarketingJourneyStep.objects.create(
            campaign=self.campaign,
            key="later-email",
            position=2,
            channel=MarketingJourneyStep.Channel.EMAIL,
            template_body="后续邮件",
        )
        future = OutreachTask.objects.create(
            campaign=self.campaign,
            audience_member=task.audience_member,
            journey_step=second_step,
            idempotency_key="future-after-positive",
        )

        record_positive_reply(task, source_reference="reply-event-1")

        future.refresh_from_db()
        self.assertEqual(future.status, OutreachTask.Status.CANCELLED)
        positive = SuppressionEntry.effective_for(
            identifier=task.audience_member.destination,
            identifier_type=SuppressionEntry.IdentifierType.EMAIL,
            channel=MarketingJourneyStep.Channel.EMAIL,
            campaign=self.campaign,
        )
        self.assertEqual(positive.reason, SuppressionEntry.Reason.POSITIVE_REPLY)

        record_unsubscribe(task, source_reference="unsubscribe-event-1")
        unsubscribed = SuppressionEntry.effective_for(
            identifier=task.audience_member.destination,
            identifier_type=SuppressionEntry.IdentifierType.EMAIL,
            channel=MarketingJourneyStep.Channel.EMAIL,
            campaign=self.campaign,
        )
        self.assertEqual(unsubscribed.reason, SuppressionEntry.Reason.UNSUBSCRIBE)
        self.assertEqual(unsubscribed.scope, SuppressionEntry.Scope.GLOBAL)

    def test_budget_and_complaint_guardrails_pause_running_campaign(self):
        _, task = self.running_campaign_with_task()
        self.campaign.budget_amount = Decimal("1.00")
        self.campaign.policy = {"cost_per_send": "1.00"}
        self.campaign.save(update_fields={"budget_amount", "policy"})
        task.status = OutreachTask.Status.ACCEPTED
        task.provider_message_id = "budget-message"
        task.save(update_fields={"status", "provider_message_id", "updated_at"})

        reason = enforce_campaign_guardrails(self.campaign)

        self.campaign.refresh_from_db()
        self.assertEqual(reason, "budget_exhausted")
        self.assertEqual(self.campaign.status, MarketingCampaign.Status.PAUSED)

        complaint_campaign = MarketingCampaign.objects.create(
            name="投诉阈值活动",
            objective="验证投诉自动暂停",
            owner=self.user,
            policy={"complaint_rate_limit": 0.5, "complaint_min_sends": 1},
        )
        complaint_step = MarketingJourneyStep.objects.create(
            campaign=complaint_campaign,
            key="email",
            position=1,
            channel=MarketingJourneyStep.Channel.EMAIL,
            template_body="测试",
        )
        self.approve_campaign(complaint_campaign)
        snapshot = AudienceSnapshot.objects.create(campaign=complaint_campaign)
        member = AudienceMember.objects.create(
            snapshot=snapshot,
            customer=self.customer,
            contact=self.contact,
            channel=MarketingJourneyStep.Channel.EMAIL,
            destination=self.contact.email,
        )
        snapshot.freeze(actor=self.user)
        complaint_campaign.transition_to(MarketingCampaign.Status.RUNNING)
        OutreachTask.objects.create(
            campaign=complaint_campaign,
            audience_member=member,
            journey_step=complaint_step,
            idempotency_key="complaint-send",
            status=OutreachTask.Status.ACCEPTED,
            provider_message_id="complaint-message",
        )
        SuppressionEntry.create_for(
            identifier=self.contact.email,
            identifier_type=SuppressionEntry.IdentifierType.EMAIL,
            reason=SuppressionEntry.Reason.COMPLAINT,
            scope=SuppressionEntry.Scope.CAMPAIGN,
            campaign=complaint_campaign,
        )

        reason = enforce_campaign_guardrails(complaint_campaign)
        complaint_campaign.refresh_from_db()
        self.assertEqual(reason, "complaint_rate_exceeded")
        self.assertEqual(complaint_campaign.status, MarketingCampaign.Status.PAUSED)

    def test_expired_sending_lease_is_recovered_by_one_worker(self):
        _, task = self.running_campaign_with_task()
        expired = timezone.now() - timedelta(minutes=1)
        OutreachTask.objects.filter(pk=task.pk).update(
            status=OutreachTask.Status.SENDING,
            lease_owner="dead-worker",
            lease_expires_at=expired,
        )

        claimed = claim_next_task("recovery-worker", now=timezone.now())

        self.assertEqual(claimed.pk, task.pk)
        self.assertEqual(claimed.lease_owner, "recovery-worker")
        self.assertGreater(claimed.lease_expires_at, timezone.now())
        self.assertIsNone(claim_next_task("other-worker", now=timezone.now()))

    def test_worker_closes_stale_attempt_when_recovering_expired_lease(self):
        _, task = self.running_campaign_with_task()
        expired = timezone.now() - timedelta(minutes=1)
        OutreachTask.objects.filter(pk=task.pk).update(
            status=OutreachTask.Status.SENDING,
            lease_owner="dead-worker",
            lease_expires_at=expired,
        )
        stale = DeliveryAttempt.objects.create(
            outreach_task=task,
            credential=self.credential,
            attempt_number=1,
            status=DeliveryAttempt.Status.SENDING,
            started_at=expired - timedelta(minutes=1),
        )
        WorkerTestChannel.outcomes = [ProviderResult.accepted("recovered-message")]

        worker = MarketingWorker(worker_id="recovery-worker")
        self.assertTrue(worker.run_once())

        stale.refresh_from_db()
        task.refresh_from_db()
        self.assertEqual(stale.status, DeliveryAttempt.Status.FAILED)
        self.assertEqual(stale.error_code, "lease_expired")
        self.assertEqual(task.status, OutreachTask.Status.ACCEPTED)
        self.assertEqual(task.delivery_attempts.count(), 2)

    def test_worker_enforces_budget_guardrail_before_external_send(self):
        _, task = self.running_campaign_with_task()
        self.campaign.budget_amount = Decimal("1.00")
        self.campaign.policy = {"cost_per_send": "1.00"}
        self.campaign.save(update_fields={"budget_amount", "policy"})
        previous_step = MarketingJourneyStep.objects.create(
            campaign=self.campaign,
            key="previous-send",
            position=2,
            channel=MarketingJourneyStep.Channel.EMAIL,
            template_body="历史发送",
        )
        OutreachTask.objects.create(
            campaign=self.campaign,
            audience_member=task.audience_member,
            journey_step=previous_step,
            idempotency_key="budget-previous-send",
            status=OutreachTask.Status.ACCEPTED,
            provider_message_id="budget-previous-message",
        )

        worker = MarketingWorker(worker_id="guardrail-worker")
        self.assertTrue(worker.run_once())

        self.campaign.refresh_from_db()
        task.refresh_from_db()
        self.assertEqual(self.campaign.status, MarketingCampaign.Status.PAUSED)
        self.assertEqual(task.status, OutreachTask.Status.CANCELLED)
        self.assertEqual(WorkerTestChannel.requests, [])

    def test_metrics_count_domain_states_and_attempts_not_logs(self):
        _, task = self.running_campaign_with_task()
        task.status = OutreachTask.Status.ACCEPTED
        task.provider_message_id = "metrics-message"
        task.save(update_fields={"status", "provider_message_id", "updated_at"})
        DeliveryAttempt.objects.create(
            outreach_task=task,
            credential=self.credential,
            attempt_number=1,
            status=DeliveryAttempt.Status.ACCEPTED,
            provider_message_id="metrics-message",
        )

        metrics = campaign_metrics(self.campaign)

        self.assertEqual(metrics["tasks_total"], 1)
        self.assertEqual(metrics["accepted"], 1)
        self.assertEqual(metrics["attempts_total"], 1)
        self.assertEqual(metrics["acceptance_rate"], 1.0)
        self.assertEqual(metrics["delivery_rate"], 0.0)
