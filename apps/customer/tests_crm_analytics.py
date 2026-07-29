from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from apps.crm.models import Lead, OpportunityStage, OpportunityStageHistory, SalesPipeline
from apps.customer.crm.services import create_opportunity, mark_opportunity_won
from apps.customer.models import Contact, Customer
from apps.department.models import Department


User = get_user_model()


class CRMAnalyticsTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(username='analytics-owner', password='password')
        self.department = Department.objects.create(name='销售分析部')
        self.customer = Customer.objects.create(name='分析客户', belong_uid=self.owner.id)
        self.pipeline = SalesPipeline.objects.create(code='analytics', name='分析流程')
        self.discovery = OpportunityStage.objects.create(
            pipeline=self.pipeline, code='discovery', name='发现', sort_order=1, probability=Decimal('20')
        )
        self.proposal = OpportunityStage.objects.create(
            pipeline=self.pipeline, code='proposal', name='报价', sort_order=2, probability=Decimal('60')
        )
        self.won = OpportunityStage.objects.create(
            pipeline=self.pipeline, code='won', name='赢单', sort_order=3,
            stage_type='won', probability=Decimal('100')
        )
        Lead.objects.create(company_name='线索一', status=Lead.Status.NEW, owner=self.owner)
        contact = Contact.objects.create(
            customer=self.customer, contact_person='分析联系人', phone='13800000001'
        )
        Lead.objects.create(
            company_name='线索二', status=Lead.Status.CONVERTED, owner=self.owner,
            converted_customer=self.customer, converted_contact=contact, converted_at=timezone.now(),
        )
        self.open_opportunity = create_opportunity(
            customer=self.customer, pipeline=self.pipeline, stage=self.proposal, owner=self.owner,
            department=self.department, name='开放商机', amount=Decimal('1000'), actor=self.owner,
            expected_close_date=date.today() + timedelta(days=14),
        )
        self.won_opportunity = create_opportunity(
            customer=self.customer, pipeline=self.pipeline, stage=self.discovery, owner=self.owner,
            department=self.department, name='赢单商机', amount=Decimal('500'), actor=self.owner,
            expected_close_date=date.today() - timedelta(days=2),
        )
        mark_opportunity_won(
            self.won_opportunity.id, expected_version=self.won_opportunity.version,
            actor=self.owner, reason='预算已批准', closed_at=timezone.now(),
        )

    def test_funnel_stage_duration_and_weighted_pipeline_are_explainable(self):
        from apps.customer.crm.analytics import sales_funnel, stage_duration_report, pipeline_summary

        funnel = sales_funnel()
        summary = pipeline_summary()
        durations = stage_duration_report()

        self.assertEqual(funnel['leads']['total'], 2)
        self.assertEqual(funnel['leads']['converted'], 1)
        self.assertEqual(funnel['opportunities']['won'], 1)
        self.assertEqual(summary['open_amount'], Decimal('1000.00'))
        self.assertEqual(summary['weighted_amount'], Decimal('600.00'))
        self.assertTrue(any(row['stage_id'] == self.discovery.id for row in durations))

    def test_snapshots_are_idempotent_and_backtest_uses_only_as_of_information(self):
        from apps.customer.crm.forecasting import backtest_forecast, create_forecast_snapshots

        snapshot_date = date.today() - timedelta(days=1)
        created = create_forecast_snapshots(snapshot_date=snapshot_date)
        repeated = create_forecast_snapshots(snapshot_date=snapshot_date)
        report = backtest_forecast(start_date=snapshot_date, end_date=date.today())

        self.assertEqual(len(created), 2)
        self.assertEqual(len(repeated), 0)
        self.assertEqual(report['sample_size'], 1)
        self.assertIn('brier_score', report)
        self.assertIn('calibration', report)
        self.assertEqual(report['model']['model_type'], 'rule_baseline')

    def test_future_stage_history_does_not_change_prior_snapshot_probability(self):
        from apps.customer.crm.forecasting import create_forecast_snapshots
        from apps.crm.models import ForecastSnapshot

        snapshot_date = date.today()
        create_forecast_snapshots(snapshot_date=snapshot_date)
        snapshot = ForecastSnapshot.objects.get(snapshot_date=snapshot_date, opportunity=self.open_opportunity)
        OpportunityStageHistory.objects.create(
            opportunity=self.open_opportunity, from_stage=self.proposal, to_stage=self.proposal,
            probability=Decimal('95'), amount=Decimal('1000'), duration_seconds=0,
        )
        snapshot.refresh_from_db()
        self.assertEqual(snapshot.probability, Decimal('55.00'))
