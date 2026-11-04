import json
from datetime import date
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.test.client import RequestFactory
from django.urls import reverse

from apps.crm.models import CustomerTeamMember, Lead, Opportunity, OpportunityStage, SalesPipeline
from apps.customer.models import Customer
from apps.department.models import Department
from apps.customer import ai_views, views


User = get_user_model()


def response_json(response):
    return json.loads(response.content.decode())


class CRMCustomerPermissionTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.id_one = User.objects.create_user(id=1, username='crm-id-one', password='password')
        self.owner = User.objects.create_user(username='crm-owner', password='password', did=10)
        self.shared = User.objects.create_user(username='crm-shared', password='password', did=20)
        self.department_user = User.objects.create_user(username='crm-department', password='password', did=30, auth_dids='10')
        self.unrelated = User.objects.create_user(username='crm-unrelated', password='password', did=40)
        self.admin = User.objects.create_superuser(username='crm-admin', password='password', email='admin@example.com')
        self.customer = Customer.objects.create(name='权限客户', belong_uid=self.owner.id, belong_did=10)

    def test_legacy_share_ids_are_exact_and_ignore_invalid_tokens(self):
        from apps.customer.crm.permissions import exact_legacy_share_ids

        self.assertEqual(exact_legacy_share_ids(' 11, 2 bad  ,003, -4, 0, 5x '), {2, 3, 11})
        self.customer.share_ids = '11, 2 bad,003'
        self.customer.save(update_fields=['share_ids'])

        from apps.customer.crm.permissions import can_access_customer, customer_scope

        self.assertFalse(can_access_customer(self.unrelated, self.customer))
        self.assertFalse(customer_scope(self.unrelated).filter(pk=self.customer.pk).exists())

        id_one_customer = Customer.objects.create(
            name='精确共享客户', belong_uid=self.unrelated.id, share_ids='11'
        )
        self.assertFalse(can_access_customer(self.id_one, id_one_customer))
        self.assertFalse(customer_scope(self.id_one).filter(pk=id_one_customer.pk).exists())

    def test_owner_team_department_and_administrator_have_customer_access(self):
        from apps.customer.crm.permissions import can_access_customer, customer_scope

        CustomerTeamMember.objects.create(customer=self.customer, user=self.shared, can_edit=True)
        self.assertTrue(can_access_customer(self.owner, self.customer))
        self.assertTrue(can_access_customer(self.shared, self.customer))
        self.assertTrue(can_access_customer(self.department_user, self.customer))
        self.assertTrue(can_access_customer(self.admin, self.customer))
        self.assertFalse(can_access_customer(self.unrelated, self.customer))
        self.assertTrue(customer_scope(self.shared).filter(pk=self.customer.pk).exists())
        self.assertTrue(customer_scope(self.department_user).filter(pk=self.customer.pk).exists())

    def test_lead_and_opportunity_scopes_apply_owner_department_and_customer_access(self):
        from apps.customer.crm.permissions import lead_scope, opportunity_scope

        department = Department.objects.create(name='销售一部')
        pipeline = SalesPipeline.objects.create(code='default', name='默认流程')
        stage = OpportunityStage.objects.create(pipeline=pipeline, code='open', name='跟进中')
        lead = Lead.objects.create(company_name='线索企业', owner=self.owner, department=department)
        opportunity = Opportunity.objects.create(
            customer=self.customer,
            pipeline=pipeline,
            stage=stage,
            name='客户商机',
            owner=self.owner,
            department=department,
        )

        self.department_user.auth_dids = str(department.id)
        self.department_user.save(update_fields=['auth_dids'])
        CustomerTeamMember.objects.create(customer=self.customer, user=self.shared)

        self.assertTrue(lead_scope(self.owner).filter(pk=lead.pk).exists())
        self.assertTrue(lead_scope(self.department_user).filter(pk=lead.pk).exists())
        self.assertFalse(lead_scope(self.unrelated).filter(pk=lead.pk).exists())
        self.assertTrue(opportunity_scope(self.shared).filter(pk=opportunity.pk).exists())
        self.assertTrue(opportunity_scope(self.department_user).filter(pk=opportunity.pk).exists())
        self.assertFalse(opportunity_scope(self.unrelated).filter(pk=opportunity.pk).exists())

    def test_customer_detail_api_and_ai_reject_the_same_unrelated_user(self):
        detail_view = views.CustomerDetailView()
        detail_view.request = self.factory.get('/')
        detail_view.request.user = self.unrelated
        self.assertFalse(detail_view.get_queryset().filter(pk=self.customer.pk).exists())

        api_request = self.factory.get('/')
        api_request.user = self.unrelated
        responses = [
            views.CustomerDetailApiView.as_view()(api_request, pk=self.customer.id),
            ai_views.ai_customer_classification(api_request, self.customer.id),
            ai_views.ai_customer_profile(api_request, self.customer.id),
        ]
        self.assertTrue(all(response.status_code == 404 for response in responses))

    def test_customer_detail_queryset_combines_private_and_public_scopes(self):
        detail_view = views.CustomerDetailView()
        detail_view.request = self.factory.get('/')
        detail_view.request.user = self.owner

        self.assertTrue(detail_view.get_queryset().filter(pk=self.customer.pk).exists())

        detail_view.request.user = self.admin
        self.assertTrue(detail_view.get_queryset().filter(pk=self.customer.pk).exists())

    def test_customer_detail_api_and_ai_allow_owner(self):
        api_request = self.factory.get('/')
        api_request.user = self.owner
        with patch('apps.customer.ai_views.default_customer_analysis_tool.classify_customer', return_value={}):
            with patch('apps.customer.ai_views.default_customer_analysis_tool.generate_customer_profile', return_value={}):
                responses = [
                    views.CustomerDetailApiView.as_view()(api_request, pk=self.customer.id),
                    ai_views.ai_customer_classification(api_request, self.customer.id),
                    ai_views.ai_customer_profile(api_request, self.customer.id),
                ]
        self.assertTrue(all(response.status_code == 200 for response in responses))

    def test_share_and_batch_delete_do_not_accept_substring_authorization(self):
        self.customer.share_ids = '11'
        self.customer.save(update_fields=['share_ids'])
        id_one = User.objects.create_user(username='crm-batch-one', password='password')
        share_request = self.factory.post(
            reverse('customer:set_customer_share', args=[self.customer.id]),
            {'user_ids[]': [self.owner.id]},
        )
        share_request.user = id_one
        batch_request = self.factory.post(
            reverse('customer:customer_batch_delete'),
            data=json.dumps({'ids': [self.customer.id]}),
            content_type='application/json',
        )
        batch_request.user = id_one
        share_response = views.set_customer_share(share_request, self.customer.id)
        batch_response = views.CustomerBatchDeleteView.as_view()(batch_request)
        self.customer.refresh_from_db()
        self.assertEqual(share_response.status_code, 404)
        self.assertEqual(batch_response.status_code, 404)
        self.assertEqual(response_json(batch_response)['status'], 'error')
        self.assertEqual(self.customer.belong_uid, self.owner.id)

    def test_public_claim_locks_the_customer_before_assignment(self):
        public_customer = Customer.objects.create(name='公海客户', belong_uid=0, belong_did=0)
        request = self.factory.post(reverse('customer:claim_public_customer', args=[public_customer.id]))
        request.user = self.shared
        with patch('apps.customer.views.Customer.objects.select_for_update', wraps=Customer.objects.select_for_update) as select_for_update:
            response = views.claim_public_customer(request, public_customer.id)

        public_customer.refresh_from_db()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response_json(response)['status'], 'success')
        self.assertEqual(public_customer.belong_uid, self.shared.id)
        self.assertEqual(public_customer.belong_did, self.shared.did)
        self.assertTrue(select_for_update.called)

    def test_authorized_auth_did_grants_department_scope(self):
        from apps.customer.crm.permissions import can_access_customer

        department_customer = Customer.objects.create(
            name='授权部门客户', belong_uid=self.unrelated.id, belong_did=77
        )
        self.department_user.auth_did = 77
        self.department_user.save(update_fields=['auth_did'])
        self.assertTrue(can_access_customer(self.department_user, department_customer))

    def test_order_batch_delete_only_operates_on_visible_customers(self):
        private_order = self.customer.orders.create(
            order_number='CRM-PERM-ORDER',
            product_name='受保护订单',
            amount=0,
            order_date=date.today(),
            create_user=self.unrelated,
        )
        request = self.factory.post(
            reverse('customer:customer_order_batch_delete'),
            data=json.dumps({'ids': [private_order.id]}),
            content_type='application/json',
        )
        request.user = self.unrelated
        response = views.CustomerOrderBatchDeleteView.as_view()(request)
        private_order.refresh_from_db()
        self.assertEqual(response.status_code, 404)
        self.assertEqual(private_order.delete_time, 0)
