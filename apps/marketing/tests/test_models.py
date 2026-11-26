from django.apps import apps
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase

from apps.customer.models import Contact, Customer
from apps.marketing.models import (
    AudienceMember,
    AudienceSnapshot,
    ChannelCredential,
    ChannelWebhookEvent,
    ConversationThread,
    DeliveryAttempt,
    MarketingCampaign,
    MarketingJourneyStep,
    OutreachTask,
    SuppressionEntry,
)
from apps.user.models import Admin


class MarketingModelTests(TestCase):
    def setUp(self):
        self.user = Admin.objects.create_user(
            username="marketing-owner",
            password="test-only-password",
        )
        self.customer = Customer.objects.create(name="上海示例科技有限公司")
        self.contact = Contact.objects.create(
            customer=self.customer,
            contact_person="张经理",
            phone="13800138000",
            email="sales@example.com",
        )

    def create_campaign(self, **overrides):
        values = {
            "name": "华东制造业拓客",
            "objective": "触达有自动化设备采购需求的企业",
            "owner": self.user,
        }
        values.update(overrides)
        return MarketingCampaign.objects.create(**values)

    def create_audience_member(self, *, frozen=False):
        campaign = self.create_campaign()
        snapshot = AudienceSnapshot.objects.create(
            campaign=campaign,
            selection_criteria={"pool": "public", "qualified": True},
        )
        member = AudienceMember.objects.create(
            snapshot=snapshot,
            customer=self.customer,
            contact=self.contact,
            channel=MarketingJourneyStep.Channel.EMAIL,
            destination="sales@example.com",
            qualification_evidence={"complete": True},
        )
        if frozen:
            snapshot.freeze(actor=self.user)
        return campaign, snapshot, member

    def create_outreach_task(self):
        campaign, snapshot, member = self.create_audience_member(frozen=True)
        step = MarketingJourneyStep.objects.create(
            campaign=campaign,
            key="intro-email",
            position=1,
            channel=MarketingJourneyStep.Channel.EMAIL,
            template_subject="关于贵司自动化项目",
            template_body="您好，{{ contact_name }}",
        )
        task = OutreachTask.objects.create(
            campaign=campaign,
            audience_member=member,
            journey_step=step,
            idempotency_key="campaign-1:member-1:intro-email",
        )
        return campaign, member, step, task

    def test_marketing_app_registers_complete_domain(self):
        model_names = {
            model.__name__
            for model in apps.get_app_config("marketing").get_models()
        }

        self.assertEqual(
            model_names,
            {
                "MarketingCampaign",
                "AudienceSnapshot",
                "AudienceMember",
                "MarketingJourneyStep",
                "OutreachTask",
                "DeliveryAttempt",
                "ChannelCredential",
                "ChannelWebhookEvent",
                "SuppressionEntry",
                "ConversationThread",
            },
        )

    def test_campaign_requires_explicit_approval_before_running(self):
        campaign = self.create_campaign()

        with self.assertRaisesMessage(ValidationError, "不允许"):
            campaign.transition_to(MarketingCampaign.Status.RUNNING)

        campaign.transition_to(MarketingCampaign.Status.VALIDATING)
        campaign.transition_to(MarketingCampaign.Status.READY)
        campaign.transition_to(
            MarketingCampaign.Status.APPROVED,
            actor=self.user,
        )
        campaign.transition_to(MarketingCampaign.Status.RUNNING)
        campaign.refresh_from_db()

        self.assertEqual(campaign.status, MarketingCampaign.Status.RUNNING)
        self.assertEqual(campaign.approved_by, self.user)
        self.assertIsNotNone(campaign.approved_at)

    def test_campaign_approval_requires_an_actor(self):
        campaign = self.create_campaign(status=MarketingCampaign.Status.READY)

        with self.assertRaisesMessage(ValidationError, "审批人"):
            campaign.transition_to(MarketingCampaign.Status.APPROVED)

    def test_campaign_database_rejects_running_without_approval(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                MarketingCampaign.objects.create(
                    name="绕过审批的活动",
                    objective="不允许直接运行",
                    status=MarketingCampaign.Status.RUNNING,
                    owner=self.user,
                )

    def test_frozen_audience_rejects_membership_changes(self):
        campaign, snapshot, member = self.create_audience_member(frozen=True)

        snapshot.refresh_from_db()
        self.assertEqual(snapshot.status, AudienceSnapshot.Status.FROZEN)
        self.assertEqual(snapshot.member_count, 1)
        self.assertEqual(snapshot.frozen_by, self.user)

        with self.assertRaisesMessage(ValidationError, "已冻结"):
            AudienceMember.objects.create(
                snapshot=snapshot,
                customer=Customer.objects.create(name="上海第二示例企业"),
                channel=MarketingJourneyStep.Channel.EMAIL,
                destination="second@example.com",
            )

        member.destination = "changed@example.com"
        with self.assertRaisesMessage(ValidationError, "已冻结"):
            member.save()
        with self.assertRaisesMessage(ValidationError, "已冻结"):
            member.delete()

        self.assertEqual(snapshot.campaign, campaign)

    def test_frozen_audience_rejects_bulk_membership_changes(self):
        _, snapshot, member = self.create_audience_member(frozen=True)

        with self.assertRaisesMessage(ValidationError, "已冻结"):
            AudienceMember.objects.filter(pk=member.pk).update(
                destination="bulk-change@example.com"
            )
        with self.assertRaisesMessage(ValidationError, "已冻结"):
            AudienceMember.objects.filter(pk=member.pk).delete()
        with self.assertRaisesMessage(ValidationError, "已冻结"):
            AudienceMember.objects.bulk_create(
                [
                    AudienceMember(
                        snapshot=snapshot,
                        customer=Customer.objects.create(
                            name="上海批量新增示例企业"
                        ),
                        channel=MarketingJourneyStep.Channel.EMAIL,
                        destination="bulk-create@example.com",
                    )
                ]
            )

    def test_mutable_audience_bulk_create_normalizes_identity(self):
        campaign = self.create_campaign()
        snapshot = AudienceSnapshot.objects.create(campaign=campaign)
        member = AudienceMember(
            snapshot=snapshot,
            customer=self.customer,
            contact=self.contact,
            channel=MarketingJourneyStep.Channel.EMAIL,
            destination=" SALES@Example.COM ",
        )

        AudienceMember.objects.bulk_create([member])
        member.refresh_from_db()

        self.assertEqual(member.destination, "sales@example.com")
        self.assertEqual(len(member.destination_hash), 64)
        self.assertEqual(member.customer_name, self.customer.name)

    def test_mutable_audience_rejects_raw_identity_update(self):
        _, _, member = self.create_audience_member()

        with self.assertRaisesMessage(ValidationError, "bulk_update"):
            AudienceMember.objects.filter(pk=member.pk).update(
                destination="raw-change@example.com"
            )

    def test_mutable_audience_bulk_update_refreshes_identity_hash(self):
        _, _, member = self.create_audience_member()
        old_hash = member.destination_hash
        member.destination = " UPDATED@Example.COM "

        AudienceMember.objects.bulk_update([member], ["destination"])
        member.refresh_from_db()

        self.assertEqual(member.destination, "updated@example.com")
        self.assertNotEqual(member.destination_hash, old_hash)
        self.assertEqual(len(member.destination_hash), 64)

    def test_audience_member_identity_is_idempotent(self):
        _, snapshot, member = self.create_audience_member()

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                AudienceMember.objects.create(
                    snapshot=snapshot,
                    customer=self.customer,
                    contact=self.contact,
                    channel=MarketingJourneyStep.Channel.EMAIL,
                    destination=" SALES@example.com ",
                )

        member.refresh_from_db()
        self.assertEqual(len(member.destination_hash), 64)
        self.assertNotEqual(member.destination_hash, member.destination)

    def test_outreach_idempotency_key_is_unique(self):
        campaign, member, step, task = self.create_outreach_task()

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                OutreachTask.objects.create(
                    campaign=campaign,
                    audience_member=member,
                    journey_step=step,
                    idempotency_key=task.idempotency_key,
                )

    def test_provider_confirmed_status_requires_provider_message_id(self):
        _, _, _, task = self.create_outreach_task()
        task.transition_to(OutreachTask.Status.SENDING)

        for status in (
            OutreachTask.Status.ACCEPTED,
            OutreachTask.Status.DELIVERED,
            OutreachTask.Status.REPLIED,
            OutreachTask.Status.BOUNCED,
        ):
            with self.subTest(status=status):
                task.status = OutreachTask.Status.SENDING
                task.provider_message_id = ""
                with self.assertRaisesMessage(
                    ValidationError,
                    "服务商消息 ID",
                ):
                    task.transition_to(status)

        task.status = OutreachTask.Status.SENDING
        task.transition_to(
            OutreachTask.Status.ACCEPTED,
            provider_message_id="smtp-message-001",
        )
        task.refresh_from_db()
        self.assertEqual(task.status, OutreachTask.Status.ACCEPTED)
        self.assertEqual(task.provider_message_id, "smtp-message-001")

    def test_database_rejects_provider_status_without_message_id(self):
        _, _, _, task = self.create_outreach_task()

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                OutreachTask.objects.filter(pk=task.pk).update(
                    status=OutreachTask.Status.ACCEPTED,
                    provider_message_id="",
                )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                DeliveryAttempt.objects.bulk_create(
                    [
                        DeliveryAttempt(
                            outreach_task=task,
                            attempt_number=1,
                            status=DeliveryAttempt.Status.ACCEPTED,
                        )
                    ]
                )

    def test_database_rejects_unaudited_manual_outcome(self):
        _, _, _, task = self.create_outreach_task()

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                DeliveryAttempt.objects.bulk_create(
                    [
                        DeliveryAttempt(
                            outreach_task=task,
                            attempt_number=1,
                            status=DeliveryAttempt.Status.ACCEPTED,
                            provider_message_id="manual-message-001",
                            outcome_source=DeliveryAttempt.OutcomeSource.MANUAL,
                        )
                    ]
                )

    def test_manual_delivery_outcome_requires_audited_source(self):
        _, _, _, task = self.create_outreach_task()

        with self.assertRaisesMessage(ValidationError, "审计"):
            DeliveryAttempt.objects.create(
                outreach_task=task,
                attempt_number=1,
                status=DeliveryAttempt.Status.ACCEPTED,
                provider_message_id="imported-message-001",
                outcome_source=DeliveryAttempt.OutcomeSource.MANUAL,
            )

        attempt = DeliveryAttempt.objects.create(
            outreach_task=task,
            attempt_number=1,
            status=DeliveryAttempt.Status.ACCEPTED,
            provider_message_id="imported-message-001",
            outcome_source=DeliveryAttempt.OutcomeSource.MANUAL,
            audited_by=self.user,
            audit_reference="工单 MKT-2026-001",
        )
        self.assertEqual(attempt.audited_by, self.user)

    def test_manual_failed_outcome_also_requires_audit(self):
        _, _, _, task = self.create_outreach_task()

        with self.assertRaisesMessage(ValidationError, "审计"):
            OutreachTask.objects.create(
                campaign=task.campaign,
                audience_member=task.audience_member,
                journey_step=task.journey_step,
                idempotency_key="manual-failed-task",
                status=OutreachTask.Status.FAILED,
                outcome_source=OutreachTask.OutcomeSource.MANUAL,
            )

    def test_delivery_attempt_identity_and_provider_id_are_enforced(self):
        _, _, _, task = self.create_outreach_task()

        with self.assertRaisesMessage(ValidationError, "服务商消息 ID"):
            DeliveryAttempt.objects.create(
                outreach_task=task,
                attempt_number=1,
                status=DeliveryAttempt.Status.DELIVERED,
            )

        DeliveryAttempt.objects.create(
            outreach_task=task,
            attempt_number=1,
            status=DeliveryAttempt.Status.FAILED,
            error_code="timeout",
        )
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                DeliveryAttempt.objects.create(
                    outreach_task=task,
                    attempt_number=1,
                    status=DeliveryAttempt.Status.FAILED,
                )

    def test_provider_message_identity_is_portable_and_scoped_to_credential(self):
        _, _, _, task = self.create_outreach_task()
        credential = ChannelCredential.objects.create(
            name="邮件主通道",
            channel=MarketingJourneyStep.Channel.EMAIL,
            provider="smtp",
        )
        DeliveryAttempt.objects.create(
            outreach_task=task,
            credential=credential,
            attempt_number=1,
            status=DeliveryAttempt.Status.ACCEPTED,
            provider_message_id="smtp-message-unique",
        )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                DeliveryAttempt.objects.create(
                    outreach_task=task,
                    credential=credential,
                    attempt_number=2,
                    status=DeliveryAttempt.Status.ACCEPTED,
                    provider_message_id="smtp-message-unique",
                )

        provider_field = DeliveryAttempt._meta.get_field("provider_message_id")
        provider_constraint = next(
            constraint
            for constraint in DeliveryAttempt._meta.constraints
            if constraint.name == "mkt_provider_message_uniq"
        )
        self.assertTrue(provider_field.null)
        self.assertIsNone(provider_constraint.condition)

    def test_suppression_matching_normalizes_identifier_and_uses_precedence(self):
        campaign = self.create_campaign()
        global_entry = SuppressionEntry.create_for(
            identifier=" SALES@Example.COM ",
            identifier_type=SuppressionEntry.IdentifierType.EMAIL,
            reason=SuppressionEntry.Reason.COMPLAINT,
            created_by=self.user,
        )
        SuppressionEntry.create_for(
            identifier="sales@example.com",
            identifier_type=SuppressionEntry.IdentifierType.EMAIL,
            reason=SuppressionEntry.Reason.UNSUBSCRIBE,
            scope=SuppressionEntry.Scope.CHANNEL,
            channel=MarketingJourneyStep.Channel.EMAIL,
            created_by=self.user,
        )
        SuppressionEntry.create_for(
            identifier="sales@example.com",
            identifier_type=SuppressionEntry.IdentifierType.EMAIL,
            reason=SuppressionEntry.Reason.MANUAL,
            scope=SuppressionEntry.Scope.CAMPAIGN,
            campaign=campaign,
            created_by=self.user,
        )

        effective = SuppressionEntry.effective_for(
            identifier="sales@example.com",
            identifier_type=SuppressionEntry.IdentifierType.EMAIL,
            channel=MarketingJourneyStep.Channel.EMAIL,
            campaign=campaign,
        )

        self.assertEqual(effective, global_entry)
        self.assertEqual(len(global_entry.identifier_hash), 64)
        self.assertNotEqual(global_entry.identifier_hash, "sales@example.com")

    def test_suppression_scope_requires_matching_context(self):
        campaign = self.create_campaign()

        with self.assertRaisesMessage(ValidationError, "渠道"):
            SuppressionEntry.create_for(
                identifier="13800138000",
                identifier_type=SuppressionEntry.IdentifierType.PHONE,
                reason=SuppressionEntry.Reason.DO_NOT_CONTACT,
                scope=SuppressionEntry.Scope.CHANNEL,
                created_by=self.user,
            )
        with self.assertRaisesMessage(ValidationError, "活动"):
            SuppressionEntry.create_for(
                identifier="13800138000",
                identifier_type=SuppressionEntry.IdentifierType.PHONE,
                reason=SuppressionEntry.Reason.DO_NOT_CONTACT,
                scope=SuppressionEntry.Scope.CAMPAIGN,
                created_by=self.user,
            )

        entry = SuppressionEntry.create_for(
            identifier="13800138000",
            identifier_type=SuppressionEntry.IdentifierType.PHONE,
            reason=SuppressionEntry.Reason.DO_NOT_CONTACT,
            scope=SuppressionEntry.Scope.CAMPAIGN,
            campaign=campaign,
            created_by=self.user,
        )
        self.assertEqual(entry.scope_key, f"campaign:{campaign.pk}")

    def test_channel_webhook_events_are_idempotent(self):
        credential = ChannelCredential.objects.create(
            name="华东邮件通道",
            channel=MarketingJourneyStep.Channel.EMAIL,
            provider="smtp",
            encrypted_payload="encrypted-placeholder",
        )
        ChannelWebhookEvent.objects.create(
            credential=credential,
            provider_event_id="evt-001",
            event_type=ChannelWebhookEvent.EventType.DELIVERED,
            provider_message_id="smtp-message-001",
            payload={"status": "delivered"},
        )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                ChannelWebhookEvent.objects.create(
                    credential=credential,
                    provider_event_id="evt-001",
                    event_type=ChannelWebhookEvent.EventType.DELIVERED,
                )

    def test_conversation_thread_has_stable_external_identity(self):
        campaign, _, member = self.create_audience_member(frozen=True)
        thread = ConversationThread.objects.create(
            external_key="email:thread-001",
            campaign=campaign,
            audience_member=member,
            customer=self.customer,
            contact=self.contact,
            channel=MarketingJourneyStep.Channel.EMAIL,
        )

        self.assertEqual(thread.status, ConversationThread.Status.OPEN)
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                ConversationThread.objects.create(
                    external_key="email:thread-001",
                    customer=self.customer,
                    channel=MarketingJourneyStep.Channel.EMAIL,
                )
