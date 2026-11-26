from decimal import Decimal
from datetime import date

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone

from apps.contract.models import Product
from apps.customer.models import Contact, Customer
from apps.department.models import Department
from apps.crm.models import (
    AutomationExecution,
    AutomationRule,
    Competitor,
    CRMEvent,
    CRMModelVersion,
    CRMAuditLog,
    CustomerTeamMember,
    ForecastSnapshot,
    Lead,
    Opportunity,
    OpportunityCompetitor,
    OpportunityProduct,
    OpportunityStage,
    OpportunityStageHistory,
    Quote,
    QuoteLine,
    QuoteVersion,
    SalesActivity,
    SalesPipeline,
    SalesTask,
    CRMImmutableError,
    OptimisticLockError,
    SoftDeleteConflictError,
)


class CRMModelTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(
            username='crm-owner', email='owner@example.com', thumb=''
        )
        cls.department = Department.objects.create(name='销售部')
        cls.customer = Customer.objects.create(name='示例客户')
        cls.contact = Contact.objects.create(
            customer=cls.customer, contact_person='联系人', phone='13800000000'
        )
        cls.product = Product.objects.create(
            name='CRM产品', code='CRM-001', price=Decimal('100.00')
        )

    def assert_integrity_error(self, callback):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                callback()

    def test_lead_requires_company_or_contact_and_score_is_bounded(self):
        lead = Lead.objects.create(company_name='线索企业', score=100)
        self.assertEqual(lead.status, Lead.Status.NEW)

        self.assert_integrity_error(lambda: Lead.objects.create())
        self.assert_integrity_error(lambda: Lead.objects.create(
            company_name='越界线索', score=101
        ))

    def test_pipeline_and_stage_have_scoped_unique_constraints(self):
        pipeline = SalesPipeline.objects.create(code='standard', name='标准流程')
        OpportunityStage.objects.create(
            pipeline=pipeline, code='open', name='初步接洽', sort_order=1
        )
        self.assert_integrity_error(lambda: SalesPipeline.objects.create(
            code='standard', name='重复流程'
        ))
        self.assert_integrity_error(lambda: OpportunityStage.objects.create(
            pipeline=pipeline, code='open', name='重复阶段', sort_order=2
        ))
        self.assert_integrity_error(lambda: OpportunityStage.objects.create(
            pipeline=pipeline, code='proposal', name='同序号阶段', sort_order=1
        ))

    def test_probability_constraints_reject_stage_and_opportunity_out_of_range(self):
        pipeline = SalesPipeline.objects.create(code='probability', name='概率流程')
        stage = OpportunityStage.objects.create(
            pipeline=pipeline, code='open', name='开放', sort_order=1
        )
        self.assert_integrity_error(lambda: OpportunityStage.objects.create(
            pipeline=pipeline, code='negative', name='负概率', sort_order=2,
            probability=Decimal('-0.01')
        ))
        self.assert_integrity_error(lambda: OpportunityStage.objects.create(
            pipeline=pipeline, code='overflow', name='超概率', sort_order=3,
            probability=Decimal('100.01')
        ))
        self.assert_integrity_error(lambda: Opportunity.objects.create(
            customer=self.customer, pipeline=pipeline, stage=stage,
            name='负概率商机', probability=Decimal('-0.01')
        ))
        self.assert_integrity_error(lambda: Opportunity.objects.create(
            customer=self.customer, pipeline=pipeline, stage=stage,
            name='超概率商机', probability=Decimal('100.01')
        ))

    def test_money_quantity_version_and_quote_line_constraints_reject_invalid_inserts(self):
        pipeline = SalesPipeline.objects.create(code='integrity', name='约束流程')
        stage = OpportunityStage.objects.create(
            pipeline=pipeline, code='open', name='开放', sort_order=1
        )
        opportunity = Opportunity.objects.create(
            customer=self.customer, pipeline=pipeline, stage=stage, name='约束商机'
        )
        self.assert_integrity_error(lambda: Opportunity.objects.create(
            customer=self.customer, pipeline=pipeline, stage=stage,
            name='负金额商机', amount=Decimal('-0.01')
        ))
        self.assert_integrity_error(lambda: Opportunity.objects.create(
            customer=self.customer, pipeline=pipeline, stage=stage,
            name='零版本商机', version=0
        ))
        self.assert_integrity_error(lambda: OpportunityProduct.objects.create(
            opportunity=opportunity, unit_price=Decimal('-0.01')
        ))
        self.assert_integrity_error(lambda: OpportunityProduct.objects.create(
            opportunity=opportunity, quantity=Decimal('0.00')
        ))
        quote = Quote.objects.create(
            quote_number='Q-integrity', opportunity=opportunity, customer=self.customer
        )
        self.assert_integrity_error(lambda: Quote.objects.create(
            quote_number='Q-negative', opportunity=opportunity, customer=self.customer,
            subtotal=Decimal('-0.01')
        ))
        self.assert_integrity_error(lambda: Quote.objects.create(
            quote_number='Q-version-zero', opportunity=opportunity,
            customer=self.customer, version_no=0
        ))
        self.assert_integrity_error(lambda: QuoteLine.objects.create(
            quote=quote, line_no=1, unit_price=Decimal('-0.01')
        ))
        self.assert_integrity_error(lambda: QuoteLine.objects.create(
            quote=quote, line_no=2, quantity=Decimal('0.00')
        ))
        QuoteLine.objects.create(quote=quote, line_no=3)
        self.assert_integrity_error(lambda: QuoteLine.objects.create(
            quote=quote, line_no=3
        ))
        self.assert_integrity_error(lambda: AutomationRule.objects.create(
            code='invalid-version', name='无效版本', trigger_type='event', version=0
        ))

    def test_opportunity_team_and_history_preserve_domain_relations(self):
        pipeline = SalesPipeline.objects.create(code='new', name='新流程')
        stage = OpportunityStage.objects.create(
            pipeline=pipeline, code='open', name='开放', sort_order=1
        )
        opportunity = Opportunity.objects.create(
            customer=self.customer,
            pipeline=pipeline,
            stage=stage,
            name='重点商机',
            owner=self.user,
            amount=Decimal('1000.00'),
        )
        CustomerTeamMember.objects.create(
            customer=self.customer, user=self.user, role='owner'
        )
        self.assert_integrity_error(lambda: CustomerTeamMember.objects.create(
            customer=self.customer, user=self.user, role='observer'
        ))
        history = OpportunityStageHistory.objects.create(
            opportunity=opportunity, to_stage=stage, changed_by=self.user,
            amount=opportunity.amount, probability=Decimal('20.00'),
            reason='创建商机',
        )
        self.assertIsNone(history.from_stage)
        self.assertEqual(
            OpportunityStageHistory._meta.ordering, ['-changed_at', '-id']
        )

    def test_product_and_quote_line_expose_calculated_line_total(self):
        pipeline = SalesPipeline.objects.create(code='quote', name='报价流程')
        stage = OpportunityStage.objects.create(
            pipeline=pipeline, code='open', name='报价', sort_order=1
        )
        opportunity = Opportunity.objects.create(
            customer=self.customer, pipeline=pipeline, stage=stage,
            name='报价商机', owner=self.user, amount=Decimal('1000.00')
        )
        line = OpportunityProduct(
            opportunity=opportunity, product=self.product, product_name='CRM产品', spec='标准版',
            quantity=Decimal('2.00'), unit_price=Decimal('100.00'),
            discount_rate=Decimal('10.00'), tax_rate=Decimal('13.00')
        )
        self.assertEqual(line.calculated_line_total, Decimal('203.40'))
        line.save()
        self.assertEqual(line.line_total, Decimal('203.40'))

        quote = Quote.objects.create(
            quote_number='Q-001', opportunity=opportunity, customer=self.customer,
            created_by=self.user, valid_until=date.today()
        )
        quote_line = QuoteLine(
            quote=quote, line_no=1, product=self.product, product_name='CRM产品', spec='标准版',
            quantity=Decimal('2.00'), unit_price=Decimal('100.00'),
            discount_rate=Decimal('10.00'), tax_rate=Decimal('13.00')
        )
        self.assertEqual(quote_line.calculated_line_total, Decimal('203.40'))
        quote_line.save()
        self.assertEqual(quote_line.line_total, Decimal('203.40'))
        self.assertEqual(quote_line.calculated_subtotal, Decimal('200.00'))
        self.assertEqual(quote_line.calculated_discount, Decimal('20.00'))
        self.assertEqual(quote_line.calculated_tax, Decimal('23.40'))
        self.assertEqual(quote_line.calculated_total, Decimal('203.40'))
        self.assertEqual(quote.calculated_subtotal, Decimal('200.00'))
        self.assertEqual(quote.calculated_discount, Decimal('20.00'))
        self.assertEqual(quote.calculated_tax, Decimal('23.40'))
        self.assertEqual(quote.calculated_total, Decimal('203.40'))

        deleted_line = QuoteLine.objects.create(
            quote=quote, line_no=2, product=self.product, product_name='附加产品',
            quantity=Decimal('1.00'), unit_price=Decimal('50.00')
        )
        self.assertEqual(quote.calculated_subtotal, Decimal('250.00'))
        self.assertEqual(quote.calculated_discount, Decimal('20.00'))
        self.assertEqual(quote.calculated_tax, Decimal('23.40'))
        self.assertEqual(quote.calculated_total, Decimal('253.40'))
        deleted_line.soft_delete()
        self.assertEqual(quote.calculated_subtotal, Decimal('200.00'))
        self.assertEqual(quote.calculated_discount, Decimal('20.00'))
        self.assertEqual(quote.calculated_tax, Decimal('23.40'))
        self.assertEqual(quote.calculated_total, Decimal('203.40'))

        empty_quote = Quote.objects.create(
            quote_number='Q-empty', opportunity=opportunity, customer=self.customer
        )
        self.assertEqual(empty_quote.calculated_total, Decimal('0.00'))

    def test_soft_delete_business_fields_are_indexed_but_history_fields_are_not(self):
        for model in (
            Lead, SalesPipeline, OpportunityStage, Opportunity, Quote, Competitor,
            AutomationRule,
        ):
            self.assertTrue(model._meta.get_field('deleted_at').db_index)
        for model in (
            CustomerTeamMember, OpportunityCompetitor, OpportunityProduct,
            QuoteLine, SalesActivity, SalesTask,
        ):
            self.assertTrue(model._meta.get_field('deleted_at').db_index)

        for model in (OpportunityStageHistory, QuoteVersion, CRMEvent, CRMAuditLog):
            self.assertFalse(any(field.name == 'deleted_at' for field in model._meta.local_fields))

    def test_editable_business_objects_support_explicit_soft_delete_and_restore(self):
        pipeline = SalesPipeline.objects.create(code='soft-delete', name='软删除流程')
        stage = OpportunityStage.objects.create(
            pipeline=pipeline, code='open', name='开放', sort_order=1
        )
        opportunity = Opportunity.objects.create(
            customer=self.customer, pipeline=pipeline, stage=stage, name='软删除商机'
        )
        opportunity_product = OpportunityProduct.objects.create(opportunity=opportunity)
        quote = Quote.objects.create(
            quote_number='Q-soft-delete', opportunity=opportunity, customer=self.customer
        )
        quote_line = QuoteLine.objects.create(quote=quote, line_no=1)
        activity = SalesActivity.objects.create(
            activity_type='note', subject='软删除活动', occurred_at=timezone.now(),
            lead=Lead.objects.create(contact_name='软删除线索')
        )
        task = SalesTask.objects.create(title='软删除任务', customer=self.customer)

        for obj in (opportunity_product, quote_line, activity, task):
            obj.soft_delete()
            self.assertTrue(obj.is_deleted)
            self.assertTrue(obj.__class__.objects.filter(pk=obj.pk).exists())
            self.assertFalse(obj.__class__.active.filter(pk=obj.pk).exists())
            obj.restore()
            self.assertFalse(obj.is_deleted)
            self.assertTrue(obj.__class__.active.filter(pk=obj.pk).exists())

        self.assertFalse(hasattr(OpportunityStageHistory, 'soft_delete'))
        self.assertFalse(hasattr(CRMEvent, 'soft_delete'))
        self.assertFalse(hasattr(CRMAuditLog, 'soft_delete'))

    def test_competitor_and_quote_versions_are_scoped_unique(self):
        competitor = Competitor.objects.create(name='竞争对手')
        pipeline = SalesPipeline.objects.create(code='comp', name='竞品流程')
        stage = OpportunityStage.objects.create(
            pipeline=pipeline, code='open', name='开放', sort_order=1
        )
        opportunity = Opportunity.objects.create(
            customer=self.customer, pipeline=pipeline, stage=stage,
            name='竞品商机', owner=self.user
        )
        OpportunityCompetitor.objects.create(
            opportunity=opportunity, competitor=competitor
        )
        self.assert_integrity_error(lambda: OpportunityCompetitor.objects.create(
            opportunity=opportunity, competitor=competitor
        ))
        quote = Quote.objects.create(
            quote_number='Q-002', opportunity=opportunity, customer=self.customer,
            created_by=self.user
        )
        QuoteVersion.objects.create(
            quote=quote, version_no=1, snapshot={'total': '0.00'},
            created_by=self.user
        )
        self.assert_integrity_error(lambda: QuoteVersion.objects.create(
            quote=quote, version_no=1, snapshot={}, created_by=self.user
        ))

    def test_sales_activity_and_task_require_at_least_one_business_object(self):
        SalesActivity.objects.create(
            activity_type='phone', subject='首次沟通', occurred_at=timezone.now(),
            owner=self.user, lead=Lead.objects.create(contact_name='潜客')
        )
        self.assert_integrity_error(lambda: SalesActivity.objects.create(
            activity_type='note', subject='孤立活动', occurred_at=timezone.now(),
            owner=self.user
        ))
        SalesTask.objects.create(
            title='跟进客户', owner=self.user, customer=self.customer
        )
        self.assert_integrity_error(lambda: SalesTask.objects.create(
            title='孤立任务', owner=self.user
        ))

    def test_event_and_automation_execution_are_idempotent(self):
        event = CRMEvent.objects.create(
            event_type='opportunity.created', aggregate_type='opportunity',
            aggregate_id='1', payload={'id': 1}, idempotency_key='evt-1'
        )
        self.assert_integrity_error(lambda: CRMEvent.objects.create(
            event_type='opportunity.created', aggregate_type='opportunity',
            aggregate_id='1', payload={}, idempotency_key='evt-1'
        ))
        rule = AutomationRule.objects.create(
            code='notify-owner', name='通知负责人', created_by=self.user,
            conditions={}, actions={}
        )
        AutomationExecution.objects.create(
            rule=rule, event=event, idempotency_key='exec-1'
        )
        self.assert_integrity_error(lambda: AutomationExecution.objects.create(
            rule=rule, event=event, idempotency_key='exec-1'
        ))

    def test_forecast_model_version_and_audit_log_have_expected_metadata(self):
        pipeline = SalesPipeline.objects.create(code='forecast', name='预测流程')
        stage = OpportunityStage.objects.create(
            pipeline=pipeline, code='open', name='开放', sort_order=1
        )
        opportunity = Opportunity.objects.create(
            customer=self.customer, pipeline=pipeline, stage=stage,
            name='预测商机', owner=self.user
        )
        ForecastSnapshot.objects.create(
            snapshot_date=date.today(), opportunity=opportunity,
            owner=self.user, stage=stage, amount=Decimal('10.00'),
            weighted_amount=Decimal('5.00')
        )
        self.assert_integrity_error(lambda: ForecastSnapshot.objects.create(
            snapshot_date=date.today(), opportunity=opportunity,
            owner=self.user, stage=stage
        ))
        CRMModelVersion.objects.create(
            name='成交预测', version='1.0', model_type='forecast',
            feature_schema={}, config={}, metrics={}
        )
        self.assert_integrity_error(lambda: CRMModelVersion.objects.create(
            name='成交预测', version='1.0', model_type='forecast'
        ))
        audit = CRMAuditLog.objects.create(
            actor=self.user, object_type='opportunity', object_id=str(opportunity.pk),
            action='created', before_data={}, after_data={}
        )
        self.assertEqual(audit._meta.ordering, ['-created_at', '-id'])

    def test_lead_conversion_integrity_and_pre_match_policy(self):
        customer = Customer.objects.create(name='转化客户')
        contact = Contact.objects.create(
            customer=customer, contact_person='转化联系人', phone='13900000000'
        )
        lead = Lead.objects.create(
            contact_name='预匹配联系人', converted_customer=customer,
            converted_contact=contact,
        )
        self.assertEqual(lead.status, Lead.Status.NEW)
        with self.assertRaises(ValidationError):
            Lead(status=Lead.Status.CONVERTED).full_clean()
        with self.assertRaises(ValidationError):
            Lead(
                company_name='不一致', converted_customer=customer,
                converted_contact=self.contact,
            ).full_clean()
        with self.assertRaises(ValidationError):
            Lead(
                company_name='缺少联系人', converted_customer=customer,
            ).full_clean()
        converted = Lead(
            company_name='已转化', status=Lead.Status.CONVERTED,
            converted_at=timezone.now(), converted_customer=customer,
            converted_contact=contact,
        )
        converted.full_clean()
        converted.save()
        with self.assertRaises(CRMImmutableError):
            Lead.objects.filter(pk=converted.pk).update(converted_at=None)
        converted.status = Lead.Status.QUALIFIED
        with self.assertRaises(CRMImmutableError):
            Lead.objects.bulk_update([converted], ['status'])

    def test_opportunity_rejects_cross_object_and_terminal_inconsistency(self):
        pipeline = SalesPipeline.objects.create(code='cross-object', name='跨对象')
        other_pipeline = SalesPipeline.objects.create(code='other', name='另一流程')
        stage = OpportunityStage.objects.create(
            pipeline=pipeline, code='open', name='开放', stage_type='open', sort_order=1
        )
        other_stage = OpportunityStage.objects.create(
            pipeline=other_pipeline, code='open', name='开放', stage_type='open', sort_order=1
        )
        other_customer = Customer.objects.create(name='另一客户')
        other_contact = Contact.objects.create(
            customer=other_customer, contact_person='另一联系人', phone='13900000001'
        )
        with self.assertRaises(ValidationError):
            Opportunity(
                customer=self.customer, pipeline=pipeline, stage=other_stage,
                primary_contact=other_contact, name='不一致商机',
            ).full_clean()
        with self.assertRaises(ValidationError):
            Opportunity(
                customer=self.customer, pipeline=pipeline, stage=stage,
                primary_contact=other_contact, name='联系人不一致',
            ).full_clean()
        with self.assertRaises(ValidationError):
            Opportunity(
                customer=self.customer, pipeline=pipeline, stage=stage,
                name='开放却关闭', forecast_category=Opportunity.ForecastCategory.CLOSED,
            ).full_clean()
        won_stage = OpportunityStage.objects.create(
            pipeline=pipeline, code='won', name='赢单', stage_type='won', sort_order=2
        )
        with self.assertRaises(ValidationError):
            Opportunity(
                customer=self.customer, pipeline=pipeline, stage=won_stage,
                name='缺少赢单原因', forecast_category=Opportunity.ForecastCategory.CLOSED,
                closed_at=timezone.now(),
            ).full_clean()
        lost_stage = OpportunityStage.objects.create(
            pipeline=pipeline, code='lost', name='输单', stage_type='lost', sort_order=3
        )
        with self.assertRaises(ValidationError):
            Opportunity(
                customer=self.customer, pipeline=pipeline, stage=lost_stage,
                name='输单却有赢单原因', forecast_category=Opportunity.ForecastCategory.CLOSED,
                closed_at=timezone.now(), won_reason='错误原因', lost_reason='价格过高',
            ).full_clean()

    def test_opportunity_queryset_cannot_bypass_consistency_fields(self):
        pipeline = SalesPipeline.objects.create(code='guarded-update', name='受保护更新')
        stage = OpportunityStage.objects.create(
            pipeline=pipeline, code='open', name='开放', stage_type='open', sort_order=1
        )
        opportunity = Opportunity.objects.create(
            customer=self.customer, pipeline=pipeline, stage=stage, name='受保护商机'
        )
        with self.assertRaises(CRMImmutableError):
            Opportunity.objects.filter(pk=opportunity.pk).update(closed_at=timezone.now())
        opportunity.closed_at = timezone.now()
        with self.assertRaises(CRMImmutableError):
            Opportunity.objects.bulk_update([opportunity], ['closed_at'])

    def test_opportunity_terminal_state_and_source_lead_customer_are_consistent(self):
        pipeline = SalesPipeline.objects.create(code='terminal', name='终态')
        won_stage = OpportunityStage.objects.create(
            pipeline=pipeline, code='won', name='赢单', stage_type='won', sort_order=1
        )
        other_customer = Customer.objects.create(name='来源客户')
        lead = Lead.objects.create(
            company_name='来源线索', status=Lead.Status.CONVERTED,
            converted_at=timezone.now(), converted_customer=other_customer,
            converted_contact=Contact.objects.create(
                customer=other_customer, contact_person='来源联系人', phone='13900000002'
            ),
        )
        with self.assertRaises(ValidationError):
            Opportunity(
                customer=self.customer, pipeline=pipeline, stage=won_stage,
                source_lead=lead, name='来源客户不一致',
                forecast_category=Opportunity.ForecastCategory.CLOSED,
                closed_at=timezone.now(), won_reason='已签约',
            ).full_clean()
        opportunity = Opportunity.objects.create(
            customer=self.customer, pipeline=pipeline, stage=won_stage,
            name='已赢单', forecast_category=Opportunity.ForecastCategory.CLOSED,
            closed_at=timezone.now(), won_reason='已签约', amount=Decimal('123.45'),
            probability=Decimal('80.00'),
        )
        self.assertEqual(opportunity.version, 1)

    def test_forecast_snapshot_preserves_historical_stage_and_calculates_weighted_amount(self):
        pipeline = SalesPipeline.objects.create(code='snapshot', name='快照')
        old_stage = OpportunityStage.objects.create(
            pipeline=pipeline, code='old', name='旧阶段', stage_type='open', sort_order=1
        )
        current_stage = OpportunityStage.objects.create(
            pipeline=pipeline, code='current', name='当前阶段', stage_type='open', sort_order=2
        )
        opportunity = Opportunity.objects.create(
            customer=self.customer, pipeline=pipeline, stage=current_stage,
            name='历史阶段商机', amount=Decimal('123.45'), probability=Decimal('80.00')
        )
        snapshot = ForecastSnapshot.objects.create(
            snapshot_date=date.today(), opportunity=opportunity, stage=old_stage,
            amount=Decimal('123.45'), probability=Decimal('80.00'),
            forecast_category=Opportunity.ForecastCategory.PIPELINE,
            weighted_amount=Decimal('0.00'),
        )
        self.assertEqual(snapshot.weighted_amount, Decimal('98.76'))
        other_pipeline = SalesPipeline.objects.create(code='snapshot-other', name='其他快照流程')
        other_stage = OpportunityStage.objects.create(
            pipeline=other_pipeline, code='other', name='其他阶段', stage_type='open', sort_order=1
        )
        with self.assertRaises(ValidationError):
            ForecastSnapshot(
                snapshot_date=date.today(), opportunity=opportunity, stage=other_stage,
                amount=Decimal('1.00'), probability=Decimal('50.00'),
                forecast_category=Opportunity.ForecastCategory.PIPELINE,
            ).full_clean()
        with self.assertRaises(ValidationError):
            ForecastSnapshot(
                snapshot_date=date.today(), opportunity=opportunity, stage=old_stage,
                forecast_category='unsupported',
            ).full_clean()

    def test_quote_line_persists_derived_components_and_quote_recalculates_atomically(self):
        pipeline = SalesPipeline.objects.create(code='quote-derived', name='报价派生')
        stage = OpportunityStage.objects.create(
            pipeline=pipeline, code='open', name='开放', stage_type='open', sort_order=1
        )
        opportunity = Opportunity.objects.create(
            customer=self.customer, pipeline=pipeline, stage=stage, name='报价派生商机'
        )
        quote = Quote.objects.create(
            quote_number='Q-derived', opportunity=opportunity, customer=self.customer
        )
        line = QuoteLine.objects.create(
            quote=quote, line_no=1, quantity=Decimal('2'), unit_price=Decimal('100'),
            discount_rate=Decimal('10'), tax_rate=Decimal('13'),
        )
        line.refresh_from_db()
        quote.refresh_from_db()
        self.assertEqual(line.subtotal, Decimal('200.00'))
        self.assertEqual(line.discount_amount, Decimal('20.00'))
        self.assertEqual(line.tax_amount, Decimal('23.40'))
        self.assertEqual(line.line_total, Decimal('203.40'))
        self.assertEqual(quote.subtotal, Decimal('200.00'))
        self.assertEqual(quote.discount_amount, Decimal('20.00'))
        self.assertEqual(quote.tax_amount, Decimal('23.40'))
        self.assertEqual(quote.total_amount, Decimal('203.40'))
        line.quantity = Decimal('3')
        line.save()
        quote.refresh_from_db()
        self.assertEqual(quote.total_amount, Decimal('305.10'))
        line.soft_delete()
        quote.refresh_from_db()
        self.assertEqual(quote.total_amount, Decimal('0.00'))
        line.restore()
        quote.refresh_from_db()
        self.assertEqual(quote.total_amount, Decimal('305.10'))

    def test_quote_and_line_bulk_updates_cannot_bypass_derived_amounts(self):
        pipeline = SalesPipeline.objects.create(code='quote-guard', name='报价保护')
        stage = OpportunityStage.objects.create(
            pipeline=pipeline, code='open', name='开放', stage_type='open', sort_order=1
        )
        opportunity = Opportunity.objects.create(
            customer=self.customer, pipeline=pipeline, stage=stage, name='报价保护商机'
        )
        quote = Quote.objects.create(
            quote_number='Q-guard', opportunity=opportunity, customer=self.customer
        )
        line = QuoteLine.objects.create(
            quote=quote, line_no=1, quantity=Decimal('1.00'), unit_price=Decimal('10.00')
        )
        with self.assertRaises(CRMImmutableError):
            QuoteLine.objects.filter(pk=line.pk).update(quantity=Decimal('2.00'))
        line.quantity = Decimal('2.00')
        with self.assertRaises(CRMImmutableError):
            QuoteLine.objects.bulk_update([line], ['quantity'])
        with self.assertRaises(CRMImmutableError):
            Quote.objects.filter(pk=quote.pk).update(total_amount=Decimal('999.00'))

    def test_append_only_models_reject_instance_and_queryset_mutation(self):
        pipeline = SalesPipeline.objects.create(code='immutable', name='不可变')
        stage = OpportunityStage.objects.create(
            pipeline=pipeline, code='open', name='开放', stage_type='open', sort_order=1
        )
        opportunity = Opportunity.objects.create(
            customer=self.customer, pipeline=pipeline, stage=stage, name='历史商机'
        )
        history = OpportunityStageHistory.objects.create(
            opportunity=opportunity, to_stage=stage
        )
        with self.assertRaises(CRMImmutableError):
            history.save()
        with self.assertRaises(CRMImmutableError):
            OpportunityStageHistory.objects.filter(pk=history.pk).update(reason='绕过')
        with self.assertRaises(CRMImmutableError):
            history.delete()
        with self.assertRaises(CRMImmutableError):
            OpportunityStageHistory.objects.filter(pk=history.pk).delete()

        quote = Quote.objects.create(
            quote_number='Q-history', opportunity=opportunity, customer=self.customer
        )
        records = [
            QuoteVersion.objects.create(quote=quote, version_no=1),
            ForecastSnapshot.objects.create(
                snapshot_date=date.today(), opportunity=opportunity, stage=stage,
                forecast_category=Opportunity.ForecastCategory.PIPELINE,
            ),
            CRMAuditLog.objects.create(
                object_type='opportunity', object_id=str(opportunity.pk),
                action='created', before_data={}, after_data={},
            ),
        ]
        for record in records:
            with self.subTest(model=record._meta.label):
                with self.assertRaises(CRMImmutableError):
                    record.save()
                with self.assertRaises(CRMImmutableError):
                    type(record).objects.filter(pk=record.pk).delete()
                with self.assertRaises(CRMImmutableError):
                    type(record).objects.bulk_update([record], ['created_at'])

    def test_event_and_execution_freeze_identity_fields_but_allow_processing_fields(self):
        event = CRMEvent.objects.create(
            event_type='identity.created', aggregate_type='customer', aggregate_id='1',
            payload={'x': 1}, idempotency_key='identity-event'
        )
        event.status = 'completed'
        event.save()
        event.event_type = 'identity.changed'
        with self.assertRaises(CRMImmutableError):
            event.save()
        with self.assertRaises(CRMImmutableError):
            CRMEvent.objects.filter(pk=event.pk).update(payload={'x': 2})
        rule = AutomationRule.objects.create(
            code='identity-rule', name='身份规则', trigger_type='event'
        )
        execution = AutomationExecution.objects.create(
            rule=rule, event=event, idempotency_key='identity-execution'
        )
        execution.status = 'completed'
        execution.result = {'ok': True}
        execution.save()
        execution.rule_id = rule.pk + 1
        with self.assertRaises(CRMImmutableError):
            execution.save()
        execution = AutomationExecution.objects.get(pk=execution.pk)
        execution.input_snapshot = {'changed': True}
        with self.assertRaises(CRMImmutableError):
            AutomationExecution.objects.bulk_update([execution], ['input_snapshot'])

    def test_optimistic_update_increments_version_and_rejects_stale_version(self):
        pipeline = SalesPipeline.objects.create(code='optimistic', name='乐观锁')
        stage = OpportunityStage.objects.create(
            pipeline=pipeline, code='open', name='开放', stage_type='open', sort_order=1
        )
        opportunity = Opportunity.objects.create(
            customer=self.customer, pipeline=pipeline, stage=stage, name='版本商机'
        )
        opportunity.optimistic_update(1, name='已更新')
        opportunity.refresh_from_db()
        self.assertEqual(opportunity.version, 2)
        with self.assertRaises(OptimisticLockError):
            opportunity.optimistic_update(1, name='过期更新')

    def test_two_stale_opportunity_copies_cannot_both_update(self):
        pipeline = SalesPipeline.objects.create(code='optimistic-race', name='并发乐观锁')
        stage = OpportunityStage.objects.create(
            pipeline=pipeline, code='open', name='开放', stage_type='open', sort_order=1
        )
        opportunity = Opportunity.objects.create(
            customer=self.customer, pipeline=pipeline, stage=stage, name='并发商机'
        )
        first = Opportunity.objects.get(pk=opportunity.pk)
        second = Opportunity.objects.get(pk=opportunity.pk)
        first.optimistic_update(first.version, name='第一个更新')
        with self.assertRaises(OptimisticLockError):
            second.optimistic_update(second.version, name='第二个更新')

    def test_soft_deleted_relationships_can_be_recreated_but_restore_detects_conflict(self):
        member = CustomerTeamMember.objects.create(customer=self.customer, user=self.user)
        member.soft_delete()
        replacement = CustomerTeamMember.objects.create(
            customer=self.customer, user=self.user
        )
        with self.assertRaises(SoftDeleteConflictError):
            member.restore()
        self.assertEqual(CustomerTeamMember.active.filter(customer=self.customer).count(), 1)

        pipeline = SalesPipeline.objects.create(code='relation', name='关系')
        stage = OpportunityStage.objects.create(
            pipeline=pipeline, code='open', name='开放', stage_type='open', sort_order=1
        )
        opportunity = Opportunity.objects.create(
            customer=self.customer, pipeline=pipeline, stage=stage, name='关系商机'
        )
        competitor = Competitor.objects.create(name='关系竞品')
        relation = OpportunityCompetitor.objects.create(
            opportunity=opportunity, competitor=competitor
        )
        relation.soft_delete()
        OpportunityCompetitor.objects.create(opportunity=opportunity, competitor=competitor)
        with self.assertRaises(SoftDeleteConflictError):
            relation.restore()

        quote = Quote.objects.create(
            quote_number='Q-line-reuse', opportunity=opportunity, customer=self.customer
        )
        line = QuoteLine.objects.create(quote=quote, line_no=1)
        line.soft_delete()
        QuoteLine.objects.create(quote=quote, line_no=1)
        with self.assertRaises(SoftDeleteConflictError):
            line.restore()

    def test_competitor_uses_is_active_and_business_indexes_are_structural_contract(self):
        self.assertTrue(hasattr(Competitor, 'is_active'))
        field_names = {field.name for field in Competitor._meta.local_fields}
        self.assertNotIn('active', field_names)
        self.assertTrue(hasattr(Competitor, 'active'))
        index_names = {index.name for index in Opportunity._meta.indexes}
        self.assertNotIn('crm_opp_owner_idx', index_names)
        self.assertNotIn('crm_opp_stage_idx', index_names)

    def test_historical_foreign_keys_are_protected(self):
        protected_fields = (
            (OpportunityStageHistory, 'opportunity'),
            (QuoteVersion, 'quote'),
            (ForecastSnapshot, 'opportunity'),
            (AutomationExecution, 'rule'),
            (AutomationExecution, 'event'),
        )
        for model, field_name in protected_fields:
            with self.subTest(model=model._meta.label, field=field_name):
                on_delete = model._meta.get_field(field_name).remote_field.on_delete
                self.assertEqual(on_delete.__name__, 'PROTECT')
