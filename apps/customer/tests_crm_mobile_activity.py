from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.utils import timezone

from apps.crm.models import CRMEvent, SalesActivity
from apps.customer.models import Customer


User = get_user_model()


class CRMMobileActivityTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(username='mobile-owner', password='password')
        self.customer = Customer.objects.create(name='移动拜访客户', belong_uid=self.owner.id)

    def test_visit_checkin_records_location_evidence_and_activity(self):
        from apps.customer.crm.mobile_activity import check_in_visit
        from apps.crm.models import MobileActivityEvidence

        activity, evidence = check_in_visit(
            customer=self.customer, actor=self.owner,
            latitude=Decimal('31.230416'), longitude=Decimal('121.473701'),
            accuracy_meters=Decimal('15.50'), address='上海市黄浦区客户现场',
            device_recorded_at=timezone.now(), notes='完成季度回顾',
        )

        self.assertEqual(activity.activity_type, 'visit')
        self.assertEqual(activity.customer, self.customer)
        self.assertEqual(evidence.evidence_type, 'checkin')
        self.assertEqual(evidence.latitude, Decimal('31.230416'))
        self.assertEqual(evidence.longitude, Decimal('121.473701'))
        self.assertEqual(MobileActivityEvidence.objects.count(), 1)
        self.assertTrue(CRMEvent.objects.filter(
            event_type='sales_activity.visit_checked_in', aggregate_id=str(activity.id)
        ).exists())

    def test_checkin_rejects_invalid_coordinates(self):
        from apps.customer.crm.mobile_activity import check_in_visit

        with self.assertRaises(ValidationError):
            check_in_visit(
                customer=self.customer, actor=self.owner,
                latitude=Decimal('95'), longitude=Decimal('121'),
                accuracy_meters=Decimal('5'), address='无效坐标',
            )

    def test_voice_transcript_preserves_provider_evidence_and_human_revision(self):
        from apps.customer.crm.mobile_activity import add_voice_transcript, confirm_transcript

        activity = SalesActivity.objects.create(
            activity_type='phone', subject='客户电话', customer=self.customer,
            occurred_at=timezone.now(), owner=self.owner, created_by=self.owner,
        )
        evidence = add_voice_transcript(
            activity=activity, actor=self.owner, provider='private-asr',
            provider_reference='recording-001', transcript='客户计划三月采购',
            confidence=Decimal('0.87'),
        )
        confirmed = confirm_transcript(
            evidence=evidence, actor=self.owner, revised_text='客户计划三月底采购'
        )

        self.assertEqual(confirmed.raw_transcript, '客户计划三月采购')
        self.assertEqual(confirmed.confirmed_transcript, '客户计划三月底采购')
        self.assertTrue(confirmed.is_human_confirmed)
        self.assertEqual(confirmed.provider, 'private-asr')
        self.assertEqual(confirmed.provider_reference, 'recording-001')
        with self.assertRaises(ValidationError):
            confirm_transcript(
                evidence=confirmed, actor=self.owner, revised_text='覆盖后的文本'
            )

    def test_source_evidence_is_immutable_after_creation(self):
        from apps.customer.crm.mobile_activity import add_voice_transcript
        from apps.crm.models import CRMImmutableError

        activity = SalesActivity.objects.create(
            activity_type='phone', subject='客户电话', customer=self.customer,
            occurred_at=timezone.now(), owner=self.owner, created_by=self.owner,
        )
        evidence = add_voice_transcript(
            activity=activity, actor=self.owner, provider='private-asr',
            provider_reference='recording-002', transcript='原始证据',
            confidence=Decimal('0.91'),
        )
        evidence.raw_transcript = '被修改的证据'

        with self.assertRaises(CRMImmutableError):
            evidence.save(update_fields=['raw_transcript'])
