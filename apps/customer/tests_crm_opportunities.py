from datetime import date, timedelta
from decimal import Decimal
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event
from unittest import skipUnless
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.db import close_old_connections, connection
from django.test import TestCase, TransactionTestCase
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
    CRMImmutableError,
    OptimisticLockError,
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

    def test_create_opportunity_allows_no_department_but_rejects_inactive_owner_and_department(self):
        from apps.customer.crm.services import OpportunityLifecycleError

        without_department = self.create_opportunity(name='无部门商机', department=None)
        self.assertIsNone(without_department.department_id)

        self.owner.status = 0
        self.owner.save(update_fields=['status'])
        with self.assertRaises(OpportunityLifecycleError):
            self.create_opportunity(name='停用负责人商机')
        self.owner.status = 1
        self.owner.save(update_fields=['status'])

        self.department.status = 0
        self.department.save(update_fields=['status'])
        with self.assertRaises(OpportunityLifecycleError):
            self.create_opportunity(name='停用部门商机')

    def test_direct_save_cannot_change_opportunity_stage(self):
        opportunity = self.create_opportunity()
        opportunity.stage = self.proposal

        with self.assertRaises(CRMImmutableError):
            opportunity.save()

    def test_direct_save_cannot_change_opportunity_amount(self):
        opportunity = self.create_opportunity()
        opportunity.amount = Decimal('1.00')

        with self.assertRaises(CRMImmutableError):
            opportunity.save(update_fields=['amount'])

    def test_direct_save_cannot_change_opportunity_closed_fields(self):
        opportunity = self.create_opportunity()
        opportunity.forecast_category = Opportunity.ForecastCategory.CLOSED
        opportunity.closed_at = timezone.now()
        opportunity.won_reason = '绕过服务关闭'

        with self.assertRaises(CRMImmutableError):
            opportunity.save()

    def test_opportunity_soft_delete_and_restore_remain_supported(self):
        opportunity = self.create_opportunity()

        opportunity.soft_delete()
        self.assertIsNotNone(opportunity.deleted_at)
        opportunity.restore()
        self.assertIsNone(opportunity.deleted_at)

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
        opportunity.refresh_from_db()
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

    def test_transition_rejects_inactive_and_deleted_pipeline(self):
        from apps.customer.crm.services import OpportunityLifecycleError, transition_opportunity

        opportunity = self.create_opportunity()
        self.proposal.entry_requirements = {}
        self.proposal.save(update_fields=['entry_requirements', 'updated_at'])
        self.pipeline.is_active = False
        self.pipeline.save(update_fields=['is_active', 'updated_at'])
        with self.assertRaises(OpportunityLifecycleError):
            transition_opportunity(
                opportunity.id, target_stage=self.proposal,
                expected_version=opportunity.version, actor=self.owner,
            )

        self.pipeline.is_active = True
        self.pipeline.save(update_fields=['is_active', 'updated_at'])
        self.pipeline.soft_delete()
        with self.assertRaises(OpportunityLifecycleError):
            transition_opportunity(
                opportunity.id, target_stage=self.proposal,
                expected_version=opportunity.version, actor=self.owner,
            )

    def test_stage_required_fields_reject_non_business_attributes(self):
        from apps.customer.crm.services import OpportunityLifecycleError, transition_opportunity

        opportunity = self.create_opportunity()
        for field_name in ('pk', 'save', 'stage', '_state', None):
            with self.subTest(field_name=field_name):
                self.proposal.entry_requirements = {'required_fields': [field_name]}
                self.proposal.save(update_fields=['entry_requirements', 'updated_at'])
                with self.assertRaises(OpportunityLifecycleError):
                    transition_opportunity(
                        opportunity.id, target_stage=self.proposal,
                        expected_version=opportunity.version, actor=self.owner,
                    )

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

    def test_product_create_automatically_syncs_amount_and_advances_version(self):
        opportunity = self.create_opportunity()
        initial_version = opportunity.version
        included = OpportunityProduct.objects.create(
            opportunity=opportunity, product_name='主产品', quantity=Decimal('2.00'), unit_price=Decimal('100.00'),
        )

        opportunity.refresh_from_db()
        self.assertEqual(opportunity.amount, included.line_total)
        self.assertEqual(opportunity.version, initial_version + 1)

    def test_product_edit_automatically_syncs_amount_and_advances_version(self):
        opportunity = self.create_opportunity()
        product = OpportunityProduct.objects.create(
            opportunity=opportunity, product_name='主产品', quantity=Decimal('1.00'), unit_price=Decimal('100.00'),
        )
        opportunity.refresh_from_db()
        version_after_create = opportunity.version

        product.quantity = Decimal('3.00')
        product.save(update_fields=['quantity'])

        opportunity.refresh_from_db()
        self.assertEqual(opportunity.amount, Decimal('300.00'))
        self.assertEqual(opportunity.version, version_after_create + 1)

    def test_product_soft_delete_and_restore_sync_amount_and_advance_version(self):
        opportunity = self.create_opportunity()
        product = OpportunityProduct.objects.create(
            opportunity=opportunity, product_name='主产品', quantity=Decimal('1.00'), unit_price=Decimal('100.00'),
        )
        opportunity.refresh_from_db()
        version_after_create = opportunity.version

        product.soft_delete()
        opportunity.refresh_from_db()
        self.assertEqual(opportunity.amount, Decimal('0.00'))
        self.assertEqual(opportunity.version, version_after_create + 1)

        product.restore()
        opportunity.refresh_from_db()
        self.assertEqual(opportunity.amount, Decimal('100.00'))
        self.assertEqual(opportunity.version, version_after_create + 2)

    def test_product_hard_delete_syncs_amount_and_advances_version(self):
        opportunity = self.create_opportunity()
        product = OpportunityProduct.objects.create(
            opportunity=opportunity, product_name='主产品', quantity=Decimal('1.00'), unit_price=Decimal('100.00'),
        )
        opportunity.refresh_from_db()
        version_after_create = opportunity.version

        product.delete()

        opportunity.refresh_from_db()
        self.assertEqual(opportunity.amount, Decimal('0.00'))
        self.assertEqual(opportunity.version, version_after_create + 1)

    def test_product_queryset_bulk_writes_are_blocked(self):
        opportunity = self.create_opportunity()
        product = OpportunityProduct.objects.create(opportunity=opportunity, product_name='主产品')

        with self.assertRaises(CRMImmutableError):
            OpportunityProduct.objects.filter(pk=product.pk).update(quantity=Decimal('2.00'))
        with self.assertRaises(CRMImmutableError):
            OpportunityProduct.objects.bulk_update([product], ['quantity'])
        with self.assertRaises(CRMImmutableError):
            OpportunityProduct.objects.bulk_create([
                OpportunityProduct(opportunity=opportunity, product_name='批量产品')
            ])
        with self.assertRaises(CRMImmutableError):
            OpportunityProduct.objects.filter(pk=product.pk).delete()

    def test_automatic_product_sync_makes_prior_opportunity_version_stale(self):
        from apps.customer.crm.services import recalculate_opportunity_amount

        opportunity = self.create_opportunity()
        stale_version = opportunity.version
        OpportunityProduct.objects.create(
            opportunity=opportunity, product_name='主产品', unit_price=Decimal('100.00')
        )

        with self.assertRaises(OptimisticLockError):
            recalculate_opportunity_amount(opportunity.id, expected_version=stale_version)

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

    def test_risk_signals_return_empty_for_deleted_or_closed_opportunity(self):
        from apps.customer.crm.services import mark_opportunity_won, opportunity_risk_signals

        deleted = self.create_opportunity(name='已删除商机')
        deleted.soft_delete()
        self.assertEqual(opportunity_risk_signals(deleted), [])

        closed = self.create_opportunity(name='已关闭商机')
        closed = mark_opportunity_won(
            closed.id, expected_version=closed.version,
            actor=self.owner, reason='正式成交',
        )
        self.assertEqual(opportunity_risk_signals(closed), [])


@skipUnless(connection.vendor == 'postgresql', '仅在 PostgreSQL 验证真实并发锁')
class CRMOpportunityPostgreSQLConcurrencyTests(TransactionTestCase):
    reset_sequences = True

    def setUp(self):
        self.owner = User.objects.create_user(username='opportunity-concurrent-owner', password='password')
        self.department = Department.objects.create(name='并发销售部')
        self.customer = Customer.objects.create(name='并发测试客户', belong_uid=self.owner.id)
        self.pipeline = SalesPipeline.objects.create(code='concurrent-pipeline', name='并发流程')
        self.stage = OpportunityStage.objects.create(
            pipeline=self.pipeline, code='discovery', name='需求发现', sort_order=1,
        )
        from apps.customer.crm.services import create_opportunity
        self.opportunity = create_opportunity(
            customer=self.customer, pipeline=self.pipeline, stage=self.stage,
            owner=self.owner, department=self.department, name='并发商机', actor=self.owner,
        )

    def test_two_stale_copies_cannot_both_optimistically_update(self):
        barrier = Barrier(2)

        def update_copy(description):
            close_old_connections()
            try:
                copy = Opportunity.objects.get(pk=self.opportunity.pk)
                barrier.wait(timeout=5)
                copy.optimistic_update(copy.version, description=description)
                return 'updated'
            except OptimisticLockError:
                return 'stale'
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(pool.map(update_copy, ('并发更新一', '并发更新二')))

        self.assertCountEqual(outcomes, ['updated', 'stale'])
        self.opportunity.refresh_from_db()
        self.assertEqual(self.opportunity.version, 2)

    def test_product_writes_wait_for_opportunity_lock_and_finish_with_exact_total(self):
        first_saved = Event()
        release_first = Event()
        second_started = Event()
        second_done = Event()

        def create_first_product():
            close_old_connections()
            try:
                from django.db import transaction
                with transaction.atomic():
                    OpportunityProduct.objects.create(
                        opportunity_id=self.opportunity.id,
                        product_name='并发产品一', unit_price=Decimal('100.00'),
                    )
                    first_saved.set()
                    self.assertTrue(release_first.wait(timeout=5))
            finally:
                close_old_connections()

        def create_second_product():
            close_old_connections()
            try:
                self.assertTrue(first_saved.wait(timeout=5))
                second_started.set()
                OpportunityProduct.objects.create(
                    opportunity_id=self.opportunity.id,
                    product_name='并发产品二', unit_price=Decimal('200.00'),
                )
                second_done.set()
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(create_first_product)
            second = pool.submit(create_second_product)
            self.assertTrue(first_saved.wait(timeout=5))
            self.assertTrue(second_started.wait(timeout=5))
            self.assertFalse(second_done.wait(timeout=0.2))
            release_first.set()
            first.result(timeout=5)
            second.result(timeout=5)

        self.opportunity.refresh_from_db()
        self.assertEqual(self.opportunity.amount, Decimal('300.00'))
        self.assertEqual(self.opportunity.version, 3)
        self.assertEqual(OpportunityProduct.active.filter(opportunity=self.opportunity).count(), 2)
