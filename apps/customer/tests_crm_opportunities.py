from datetime import date, timedelta
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from apps.crm.models import (
    CRMAuditLog,
    CRMEvent,
    Competitor,
    Opportunity,
    OpportunityCompetitor,
    OpportunityProduct,
    OpportunityStage,
    OpportunityStageHistory,
    SalesActivity,
    SalesPipeline,
)
from apps.customer.models import Contact, Customer
from apps.department.models import Department


User = get_user_model()


class CRMOpportunityServiceTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(username='opportunity-owner', password='password', did=1)
        self.department = Department.objects.create(name='商机销售部')
        self.customer = Customer.objects.create(name='商机示例客户', belong_uid=self.owner.id)
        self.contact = Contact.objects.create(
            customer=self.customer,
            contact_person='采购负责人',
            phone='13800138001',
            email='buyer@example.com',
            is_primary=True,
        )
        self.other_customer = Customer.objects.create(name='其他客户', belong_uid=self.owner.id)
        self.other_contact = Contact.objects.create(
            customer=self.other_customer,
            contact_person='其他联系人',
            phone='13800138002',
            email='other@example.com',
        )
        self.pipeline = SalesPipeline.objects.create(code='opportunity-test', name='商机测试流程')
        self.discovery = OpportunityStage.objects.create(
            pipeline=self.pipeline, code='discovery', name='需求发现', sort_order=1,
            probability=Decimal('10.00'),
        )
        self.proposal = OpportunityStage.objects.create(
            pipeline=self.pipeline, code='proposal', name='方案报价', sort_order=2,
            probability=Decimal('55.00'),
            entry_requirements={
                'required_fields': ['decision_criteria'],
                'require_primary_contact': True,
                'require_products': True,
            },
        )
        self.won = OpportunityStage.objects.create(
            pipeline=self.pipeline, code='won', name='赢单', sort_order=3,
            probability=Decimal('100.00'), stage_type=OpportunityStage.StageType.WON,
        )
        self.lost = OpportunityStage.objects.create(
            pipeline=self.pipeline, code='lost', name='输单', sort_order=4,
            probability=Decimal('0.00'), stage_type=OpportunityStage.StageType.LOST,
        )

    def create_opportunity(self, **overrides):
        from apps.customer.crm.services import create_opportunity

        values = {
            'customer': self.customer,
            'primary_contact': self.contact,
            'pipeline': self.pipeline,
            'stage': self.discovery,
            'owner': self.owner,
            'department': self.department,
            'name': '年度平台采购',
            'amount': Decimal('100000.00'),
            'expected_close_date': date.today() + timedelta(days=30),
            'actor': self.owner,
        }
        values.update(overrides)
        return create_opportunity(**values)

    def test_create_default_pipeline_is_idempotent_and_has_private_b2b_stages(self):
        from apps.customer.crm.services import create_default_pipeline

        first = create_default_pipeline(actor=self.owner)
        second = create_default_pipeline(actor=self.owner)

        self.assertEqual(first.id, second.id)
        self.assertTrue(first.is_default)
        stages = list(first.stages.order_by('sort_order').values_list('code', 'probability', 'stage_type'))
        self.assertEqual(
            stages,
            [
                ('discovery', Decimal('10.00'), 'open'),
                ('qualification', Decimal('25.00'), 'open'),
                ('proposal', Decimal('50.00'), 'open'),
                ('negotiation', Decimal('75.00'), 'open'),
                ('won', Decimal('100.00'), 'won'),
                ('lost', Decimal('0.00'), 'lost'),
            ],
        )
        self.assertEqual(SalesPipeline.objects.filter(code='enterprise-b2b-default').count(), 1)

    def test_create_opportunity_validates_relationships_and_records_initial_history_event_audit(self):
        from apps.customer.crm.services import OpportunityLifecycleError

        opportunity = self.create_opportunity()

        self.assertEqual(opportunity.probability, Decimal('10.00'))
        history = OpportunityStageHistory.objects.get(opportunity=opportunity)
        self.assertIsNone(history.from_stage)
        self.assertEqual(history.to_stage, self.discovery)
        self.assertEqual(history.duration_seconds, 0)
        self.assertTrue(CRMEvent.objects.filter(event_type='opportunity.created', aggregate_id=str(opportunity.id)).exists())
        self.assertTrue(CRMAuditLog.objects.filter(action='opportunity_created', object_id=str(opportunity.id)).exists())
        with self.assertRaises(OpportunityLifecycleError):
            self.create_opportunity(primary_contact=self.other_contact)

    def test_transition_enforces_stage_requirements_and_updates_history_probability_and_close_date(self):
        from apps.customer.crm.services import OpportunityLifecycleError, transition_opportunity

        entered_at = timezone.now().replace(microsecond=0) - timedelta(days=2, minutes=3)
        opportunity = self.create_opportunity()
        opportunity.optimistic_update(opportunity.version, stage_entered_at=entered_at)
        opportunity.refresh_from_db()

        with self.assertRaises(OpportunityLifecycleError):
            transition_opportunity(
                opportunity.id, target_stage=self.proposal, expected_version=opportunity.version,
                actor=self.owner,
            )

        OpportunityProduct.objects.create(
            opportunity=opportunity, product_name='SaaS 授权', quantity=Decimal('1.00'),
            unit_price=Decimal('100000.00'),
        )
        opportunity.optimistic_update(opportunity.version, decision_criteria='采购委员会已确认评审标准')
        opportunity.refresh_from_db()
        transitioned = transition_opportunity(
            opportunity.id, target_stage=self.proposal, expected_version=opportunity.version,
            actor=self.owner, expected_close_date=date.today() + timedelta(days=45),
        )

        self.assertEqual(transitioned.stage, self.proposal)
        self.assertEqual(transitioned.probability, Decimal('55.00'))
        self.assertEqual(transitioned.expected_close_date, date.today() + timedelta(days=45))
        history = OpportunityStageHistory.objects.filter(opportunity=opportunity).order_by('-id').first()
        self.assertEqual(history.from_stage, self.discovery)
        self.assertEqual(history.to_stage, self.proposal)
        self.assertGreaterEqual(history.duration_seconds, 2 * 24 * 60 * 60)
        self.assertTrue(CRMEvent.objects.filter(event_type='opportunity.stage_changed', aggregate_id=str(opportunity.id)).exists())
        self.assertTrue(CRMAuditLog.objects.filter(action='opportunity_stage_changed', object_id=str(opportunity.id)).exists())

    def test_transition_rejects_pipeline_mismatch_stale_version_and_rolls_back_on_audit_failure(self):
        from apps.customer.crm.services import OpportunityLifecycleError, transition_opportunity
        from apps.crm.models import OptimisticLockError

        opportunity = self.create_opportunity()
        other_pipeline = SalesPipeline.objects.create(code='other-opportunity', name='其他流程')
        other_stage = OpportunityStage.objects.create(
            pipeline=other_pipeline, code='other', name='其他阶段', sort_order=1,
        )
        with self.assertRaises(OpportunityLifecycleError):
            transition_opportunity(
                opportunity.id, target_stage=other_stage, expected_version=opportunity.version,
                actor=self.owner,
            )
        with self.assertRaises(OptimisticLockError):
            transition_opportunity(
                opportunity.id, target_stage=self.proposal, expected_version=opportunity.version - 1,
                actor=self.owner,
            )
        self.proposal.entry_requirements = {}
        self.proposal.save(update_fields=['entry_requirements', 'updated_at'])
        with patch('apps.customer.crm.services.CRMAuditLog.objects.create', side_effect=RuntimeError('audit down')):
            with self.assertRaises(RuntimeError):
                transition_opportunity(
                    opportunity.id, target_stage=self.proposal, expected_version=opportunity.version,
                    actor=self.owner,
                )
        opportunity.refresh_from_db()
        self.assertEqual(opportunity.stage, self.discovery)
        self.assertEqual(OpportunityStageHistory.objects.filter(opportunity=opportunity).count(), 1)
        self.assertFalse(CRMEvent.objects.filter(event_type='opportunity.stage_changed').exists())

    def test_mark_won_and_lost_require_reason_use_terminal_stage_and_keep_reasons_exclusive(self):
        from apps.customer.crm.services import OpportunityLifecycleError, mark_opportunity_lost, mark_opportunity_won

        opportunity = self.create_opportunity()
        with self.assertRaises(OpportunityLifecycleError):
            mark_opportunity_won(opportunity.id, expected_version=opportunity.version, actor=self.owner, reason='')
        won = mark_opportunity_won(
            opportunity.id, expected_version=opportunity.version, actor=self.owner,
            reason='预算已批准', closed_at=timezone.now(),
        )
        self.assertEqual(won.stage, self.won)
        self.assertEqual(won.forecast_category, Opportunity.ForecastCategory.CLOSED)
        self.assertEqual(won.won_reason, '预算已批准')
        self.assertEqual(won.lost_reason, '')
        self.assertIsNotNone(won.closed_at)

        lost_opportunity = self.create_opportunity(name='竞品商机')
        lost = mark_opportunity_lost(
            lost_opportunity.id, expected_version=lost_opportunity.version, actor=self.owner,
            reason='选择竞品', closed_at=timezone.now(),
        )
        self.assertEqual(lost.stage, self.lost)
        self.assertEqual(lost.won_reason, '')
        self.assertEqual(lost.lost_reason, '选择竞品')

    def test_recalculate_amount_uses_only_active_products_and_advances_version(self):
        from apps.customer.crm.services import recalculate_opportunity_amount

        opportunity = self.create_opportunity()
        included = OpportunityProduct.objects.create(
            opportunity=opportunity, product_name='主产品', quantity=Decimal('2.00'), unit_price=Decimal('100.00'),
        )
        excluded = OpportunityProduct.objects.create(
            opportunity=opportunity, product_name='已删除产品', quantity=Decimal('1.00'), unit_price=Decimal('999.00'),
        )
        excluded.soft_delete()
        recalculated = recalculate_opportunity_amount(opportunity.id, expected_version=opportunity.version)

        self.assertEqual(recalculated.amount, included.line_total)
        self.assertEqual(recalculated.version, opportunity.version + 1)

    def test_competitor_upsert_restores_active_relationship_without_duplicate(self):
        from apps.customer.crm.services import add_or_update_opportunity_competitor

        opportunity = self.create_opportunity()
        competitor = Competitor.objects.create(name='竞争对手 A')
        first = add_or_update_opportunity_competitor(
            opportunity.id, competitor=competitor, status='active', influence='high', notes='价格压力', actor=self.owner,
        )
        first.soft_delete()
        second = add_or_update_opportunity_competitor(
            opportunity.id, competitor=competitor, status='watch', influence='medium', notes='重新评估', actor=self.owner,
        )
        self.assertEqual(first.id, second.id)
        self.assertIsNone(second.deleted_at)
        self.assertEqual(second.status, 'watch')
        self.assertEqual(OpportunityCompetitor.objects.filter(opportunity=opportunity, competitor=competitor).count(), 1)

    def test_risk_signals_are_explainable_and_do_not_write(self):
        from apps.customer.crm.services import opportunity_risk_signals

        opportunity = self.create_opportunity(primary_contact=None, expected_close_date=date.today() - timedelta(days=3))
        opportunity.optimistic_update(
            opportunity.version,
            amount=Decimal('300000.00'), probability=Decimal('10.00'),
            stage_entered_at=timezone.now() - timedelta(days=20),
        )
        opportunity.refresh_from_db()
        before_events = CRMEvent.objects.count()
        before_audits = CRMAuditLog.objects.count()

        signals = opportunity_risk_signals(opportunity, now=timezone.now())

        codes = {signal['code'] for signal in signals}
        self.assertTrue({'overdue_expected_close', 'stale_activity', 'stage_stalled', 'low_probability_high_amount', 'missing_primary_contact', 'missing_products'}.issubset(codes))
        self.assertTrue(all({'code', 'severity', 'message', 'evidence'} <= signal.keys() for signal in signals))
        self.assertEqual(CRMEvent.objects.count(), before_events)
        self.assertEqual(CRMAuditLog.objects.count(), before_audits)
