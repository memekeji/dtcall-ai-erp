from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.conf import settings
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.crm.models import OpportunityStage, SalesPipeline
from apps.customer.crm.forecasting import create_forecast_snapshots
from apps.customer.crm.services import create_opportunity
from apps.customer.models import Customer
from apps.department.models import Department


User = get_user_model()
TEST_MIDDLEWARE = [
    item for item in settings.MIDDLEWARE
    if item not in {
        'apps.system.middleware.permission_middleware.PermissionMiddleware',
        'apps.system.middleware.database_setup_middleware.DatabaseSetupMiddleware',
    }
]


@override_settings(MIDDLEWARE=TEST_MIDDLEWARE)
class CRMDashboardViewTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(username='dashboard-owner', password='password')
        self.other = User.objects.create_user(username='dashboard-other', password='password')
        department = Department.objects.create(name='驾驶舱销售部')
        pipeline = SalesPipeline.objects.create(code='dashboard', name='驾驶舱流程')
        stage = OpportunityStage.objects.create(
            pipeline=pipeline, code='open', name='推进中', sort_order=1, probability=Decimal('50')
        )
        customer = Customer.objects.create(name='可见客户', belong_uid=self.owner.id)
        hidden_customer = Customer.objects.create(name='隐藏客户', belong_uid=self.other.id)
        self.visible = create_opportunity(
            customer=customer, pipeline=pipeline, stage=stage, owner=self.owner,
            department=department, name='可见商机', amount=Decimal('1000'), actor=self.owner,
        )
        create_opportunity(
            customer=hidden_customer, pipeline=pipeline, stage=stage, owner=self.other,
            department=department, name='隐藏商机', amount=Decimal('9000'), actor=self.other,
        )
        create_forecast_snapshots(snapshot_date=date.today())
        self.client.force_login(self.owner)

    def test_dashboard_metrics_are_scoped_and_have_drilldowns(self):
        response = self.client.get(reverse('customer:crm_dashboard'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '1,000.00')
        self.assertNotContains(response, '9,000.00')
        self.assertContains(response, reverse('customer:crm_opportunity_list'))

    def test_forecast_view_filters_date_and_hides_unrelated_opportunities(self):
        response = self.client.get(reverse('customer:crm_forecast'), {'snapshot_date': date.today().isoformat()})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.visible.name)
        self.assertNotContains(response, '隐藏商机')

    def test_dashboard_rejects_invalid_date_filter(self):
        response = self.client.get(reverse('customer:crm_dashboard'), {'start_date': 'not-a-date'})
        self.assertEqual(response.status_code, 400)
