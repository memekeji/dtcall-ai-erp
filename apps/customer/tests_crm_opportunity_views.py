import json
from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.conf import settings
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.crm.models import (
    Opportunity,
    OpportunityStage,
    SalesActivity,
    SalesPipeline,
    SalesTask,
)
from apps.customer.crm.services import create_opportunity
from apps.customer.models import Customer, FollowRecord
from apps.department.models import Department


User = get_user_model()
TEST_MIDDLEWARE = [
    middleware for middleware in settings.MIDDLEWARE
    if middleware not in {
        'apps.system.middleware.permission_middleware.PermissionMiddleware',
        'apps.system.middleware.database_setup_middleware.DatabaseSetupMiddleware',
    }
]


@override_settings(MIDDLEWARE=TEST_MIDDLEWARE)
class CRMOpportunityWorkflowViewTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(
            username='pipeline-owner', password='password', name='销售负责人'
        )
        self.other_user = User.objects.create_user(
            username='pipeline-other', password='password', name='无权限用户'
        )
        self.department = Department.objects.create(name='商机销售部')
        self.customer = Customer.objects.create(
            name='华东制造有限公司', belong_uid=self.owner.id, belong_did=self.department.id
        )
        self.pipeline = SalesPipeline.objects.create(
            code='enterprise-sales', name='企业销售流程', is_default=True
        )
        self.discovery = OpportunityStage.objects.create(
            pipeline=self.pipeline, code='discovery', name='需求发现',
            sort_order=1, probability=Decimal('20.00'),
        )
        self.proposal = OpportunityStage.objects.create(
            pipeline=self.pipeline, code='proposal', name='方案评估',
            sort_order=2, probability=Decimal('60.00'),
        )
        self.won = OpportunityStage.objects.create(
            pipeline=self.pipeline, code='won', name='赢单', sort_order=3,
            probability=Decimal('100.00'), stage_type=OpportunityStage.StageType.WON,
        )
        self.lost = OpportunityStage.objects.create(
            pipeline=self.pipeline, code='lost', name='输单', sort_order=4,
            probability=Decimal('0.00'), stage_type=OpportunityStage.StageType.LOST,
        )
        self.opportunity = self.create_opportunity()
        self.client.force_login(self.owner)

    def create_opportunity(self, **overrides):
        values = {
            'customer': self.customer,
            'pipeline': self.pipeline,
            'stage': self.discovery,
            'owner': self.owner,
            'department': self.department,
            'name': '华东制造年度采购',
            'amount': Decimal('120000.00'),
            'expected_close_date': date.today() + timedelta(days=30),
            'actor': self.owner,
        }
        values.update(overrides)
        return create_opportunity(**values)

    def post_json(self, name, payload, *, args=None):
        return self.client.post(
            reverse(name, args=args),
            data=json.dumps(payload),
            content_type='application/json',
        )

    def test_workbench_metrics_are_scoped_and_expose_drilldown_counts(self):
        SalesTask.objects.create(
            title='准备方案评审', customer=self.customer, opportunity=self.opportunity,
            owner=self.owner, created_by=self.owner,
            due_at=timezone.now() - timedelta(hours=1),
        )
        hidden_customer = Customer.objects.create(name='隐藏客户', belong_uid=self.other_user.id)
        self.create_opportunity(customer=hidden_customer, owner=self.other_user, name='隐藏商机')

        response = self.client.get(reverse('customer:crm_workbench'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '销售工作台')
        metrics = response.context['workbench_metrics']
        self.assertEqual(metrics['open_opportunities']['count'], 1)
        self.assertEqual(metrics['overdue_tasks']['count'], 1)
        self.assertIn('url', metrics['risk_opportunities'])
        self.assertEqual(len(response.context['dashboard_metrics']), 4)

    def test_dashboard_route_redirects_to_merged_workbench(self):
        response = self.client.get(reverse('customer:crm_dashboard'), {
            'start_date': '2026-07-01',
            'end_date': '2026-07-31',
        })

        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            response['Location'],
            reverse('customer:crm_workbench') + '?start_date=2026-07-01&end_date=2026-07-31',
        )

    def test_pipeline_data_filters_and_returns_kanban_stage_payload(self):
        another_pipeline = SalesPipeline.objects.create(code='renewal-sales', name='续约流程')
        another_stage = OpportunityStage.objects.create(
            pipeline=another_pipeline, code='renewal', name='续约评估', sort_order=1
        )
        self.create_opportunity(
            pipeline=another_pipeline, stage=another_stage, name='续约商机', amount=Decimal('9000.00')
        )

        response = self.client.get(reverse('customer:crm_opportunity_list_data'), {
            'pipeline_id': self.pipeline.id, 'view': 'kanban', 'q': '年度采购',
        })

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload['code'], 0)
        self.assertEqual(payload['count'], 1)
        self.assertEqual(payload['data'][0]['id'], self.opportunity.id)
        self.assertEqual([stage['id'] for stage in payload['stages']], [
            self.discovery.id, self.proposal.id, self.won.id, self.lost.id,
        ])
        self.assertEqual(payload['stages'][0]['opportunities'][0]['id'], self.opportunity.id)

    def test_stage_move_uses_domain_service_and_returns_validation_error(self):
        response = self.post_json('customer:crm_opportunity_stage_move', {
            'stage_id': self.proposal.id,
            'version': self.opportunity.version,
            'reason': '客户已进入方案评审',
        }, args=[self.opportunity.id])

        self.assertEqual(response.status_code, 200)
        self.opportunity.refresh_from_db()
        self.assertEqual(self.opportunity.stage, self.proposal)
        self.assertEqual(self.opportunity.version, 2)
        self.assertEqual(self.opportunity.stage_history.count(), 2)

        stale = self.post_json('customer:crm_opportunity_stage_move', {
            'stage_id': self.discovery.id,
            'version': 1,
        }, args=[self.opportunity.id])
        self.assertEqual(stale.status_code, 409)
        self.assertEqual(stale.json()['code'], 409)

    def test_opportunity_detail_combines_stage_history_activities_and_legacy_followups(self):
        SalesActivity.objects.create(
            activity_type='meeting', subject='方案评审会议', content='确认采购范围',
            occurred_at=timezone.now(), customer=self.customer, opportunity=self.opportunity,
            owner=self.owner, created_by=self.owner,
        )
        FollowRecord.objects.create(
            customer=self.customer, follow_type='phone', content='遗留电话跟进', follow_user=self.owner,
        )

        response = self.client.get(reverse('customer:crm_opportunity_detail', args=[self.opportunity.id]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '方案评审会议')
        self.assertContains(response, '遗留电话跟进')
        self.assertContains(response, '阶段历史')

    def test_activity_and_task_center_supports_create_and_complete(self):
        activity = self.post_json('customer:crm_activity_create', {
            'opportunity_id': self.opportunity.id,
            'activity_type': 'phone', 'subject': '确认采购预算', 'content': '预算已进入审批',
        })
        task = self.post_json('customer:crm_task_create', {
            'opportunity_id': self.opportunity.id,
            'title': '发送正式报价', 'priority': 'high',
            'due_at': (timezone.now() + timedelta(days=1)).strftime('%Y-%m-%dT%H:%M'),
        })

        self.assertEqual(activity.status_code, 201)
        self.assertEqual(task.status_code, 201)
        task_id = task.json()['data']['id']
        completed = self.post_json('customer:crm_task_complete', {
            'result': '报价已发送客户',
        }, args=[task_id])

        self.assertEqual(completed.status_code, 200)
        saved_task = SalesTask.objects.get(pk=task_id)
        self.assertEqual(saved_task.status, 'completed')
        self.assertIsNotNone(saved_task.completed_at)
        self.assertEqual(saved_task.result, '报价已发送客户')
        center = self.client.get(reverse('customer:crm_activity_task_center'))
        self.assertContains(center, '活动与任务')
        self.assertContains(center, '确认采购预算')

    def test_customer_360_aggregates_crm_opportunities_tasks_activities_and_risks(self):
        SalesActivity.objects.create(
            activity_type='note', subject='客户动态', occurred_at=timezone.now(),
            customer=self.customer, opportunity=self.opportunity, owner=self.owner, created_by=self.owner,
        )
        SalesTask.objects.create(
            title='推进采购决策', customer=self.customer, opportunity=self.opportunity,
            owner=self.owner, created_by=self.owner,
        )

        response = self.client.get(reverse('customer:customer_detail', args=[self.customer.id]))

        self.assertEqual(response.status_code, 200)
        customer_360 = response.context['crm_360']
        self.assertEqual([item.id for item in customer_360['opportunities']], [self.opportunity.id])
        self.assertEqual(customer_360['tasks'][0].title, '推进采购决策')
        self.assertEqual(customer_360['activities'][0].subject, '客户动态')
        self.assertTrue(customer_360['risks'])
        self.assertContains(response, '客户 360')

    def test_legacy_opportunity_url_now_serves_pipeline_and_keeps_scope(self):
        response = self.client.get(reverse('customer:opportunity_list'))
        data_response = self.client.get(reverse('customer:opportunity_list_data'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '商机管道')
        self.assertEqual(data_response.status_code, 200)
        self.assertEqual(data_response.json()['data'][0]['id'], self.opportunity.id)

        self.client.force_login(self.other_user)
        denied = self.client.get(reverse('customer:crm_opportunity_detail', args=[self.opportunity.id]))
        self.assertEqual(denied.status_code, 404)
