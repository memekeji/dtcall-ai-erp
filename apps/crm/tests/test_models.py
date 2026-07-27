from decimal import Decimal
from datetime import date

from django.contrib.auth import get_user_model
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
