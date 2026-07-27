import json
from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.conf import settings
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.crm.models import OpportunityStage, Quote, SalesPipeline
from apps.customer.crm.services import create_opportunity
from apps.customer.models import Customer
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
class CRMQuoteViewTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(username='quote-view-owner', password='password')
        self.other = User.objects.create_user(username='quote-view-other', password='password')
        department = Department.objects.create(name='报价视图部')
        customer = Customer.objects.create(name='报价视图客户', belong_uid=self.owner.id)
        pipeline = SalesPipeline.objects.create(code='quote-view', name='报价视图流程')
        stage = OpportunityStage.objects.create(
            pipeline=pipeline, code='quote', name='报价', sort_order=1, probability=Decimal('50')
        )
        self.opportunity = create_opportunity(
            customer=customer, pipeline=pipeline, stage=stage, owner=self.owner,
            department=department, name='报价视图商机', actor=self.owner,
        )
        self.client.force_login(self.owner)

    def post_json(self, name, payload, *, args):
        return self.client.post(
            reverse(name, args=args), data=json.dumps(payload), content_type='application/json'
        )

    def test_create_list_and_detail_are_scoped(self):
        response = self.client.post(reverse('customer:crm_quote_create'), {
            'opportunity_id': self.opportunity.id,
            'currency': 'CNY',
            'valid_until': (date.today() + timedelta(days=30)).isoformat(),
            'terms': '按年服务', 'notes': '视图测试',
        })
        self.assertEqual(response.status_code, 201)
        quote = Quote.objects.get(pk=response.json()['data']['id'])
        self.assertContains(self.client.get(reverse('customer:crm_quote_list')), quote.quote_number)
        self.assertContains(self.client.get(reverse('customer:crm_quote_detail', args=[quote.id])), '报价明细')

        self.client.force_login(self.other)
        self.assertEqual(
            self.client.get(reverse('customer:crm_quote_detail', args=[quote.id])).status_code, 404
        )

    def test_draft_line_and_lifecycle_actions_are_available_as_json(self):
        quote = Quote.objects.create(
            quote_number='Q-view-actions', opportunity=self.opportunity,
            customer=self.opportunity.customer, created_by=self.owner,
        )
        response = self.post_json('customer:crm_quote_add_line', {
            'product_name': '实施服务', 'quantity': '1', 'unit_price': '2000',
            'cost_price': '1000', 'discount_rate': '0', 'tax_rate': '0',
        }, args=[quote.id])
        self.assertEqual(response.status_code, 201)
        response = self.post_json('customer:crm_quote_submit', {}, args=[quote.id])
        self.assertEqual(response.status_code, 200)
        quote.refresh_from_db()
        self.assertEqual(quote.status, 'submitted')
