from unittest.mock import patch

from django.test import RequestFactory, SimpleTestCase, TestCase
from django.urls import reverse

from apps.common.services import CommonService
from apps.common.views_utils import get_pagination_params
from apps.contract.models import Contract
from apps.customer.models import Customer, CustomerContract, CustomerOrder
from apps.project.models import Project
from apps.user.models import Admin


class PaginationParameterTests(SimpleTestCase):
    def setUp(self):
        self.factory = RequestFactory()

    def test_generic_pagination_recovers_from_invalid_values(self):
        request = self.factory.get('/records/', {'page': 'invalid', 'limit': '0'})

        self.assertEqual(get_pagination_params(request), (1, 20))

    def test_generic_pagination_bounds_page_size(self):
        request = self.factory.get('/records/', {'page': '2', 'limit': '10000'})

        self.assertEqual(get_pagination_params(request), (2, 100))

    @patch('apps.system.config_service.config_service.get_int_config')
    def test_common_page_size_bounds_request_and_config_values(self, get_int_config):
        get_int_config.return_value = 10000
        request = self.factory.get('/records/', {'limit': '10000'})

        self.assertEqual(CommonService.get_page_size(request), 100)

        request = self.factory.get('/records/', {'limit': 'invalid'})
        self.assertEqual(CommonService.get_page_size(request), 100)


class BusinessContextTests(TestCase):
    def setUp(self):
        self.user = Admin.objects.create_user(
            username='business-context-user',
            email='business-context@example.com',
            password='password123',
        )
        self.user.is_superuser = True
        self.user.save(update_fields=['is_superuser'])
        self.customer = Customer.objects.create(
            name='关联测试客户',
            address='深圳市南山区科技园',
            tax_mobile='0755-12345678',
            belong_uid=self.user.id,
            admin_id=self.user.id,
            delete_time=0,
        )
        self.customer_contract = CustomerContract.objects.create(
            customer=self.customer,
            contract_number='CUSTOMER-CT-001',
            name='客户合同',
            amount='10000.00',
            sign_date='2026-08-11',
            create_user=self.user,
            delete_time=0,
        )
        self.sales_contract = Contract.objects.create(
            code='SALES-CT-001',
            name='销售合同',
            customer_id=self.customer.id,
            customer=self.customer.name,
            contact_name='张经理',
            contact_mobile='13800000000',
            contact_address=self.customer.address,
            cost='12000.00',
            sign_time=1786406400,
            start_time=1786406400,
            end_time=1789084800,
            admin_id=self.user.id,
        )
        self.order = CustomerOrder.objects.create(
            customer=self.customer,
            contract=self.customer_contract,
            order_number='ORDER-CTX-001',
            product_name='实施服务',
            amount='6000.00',
            order_date='2026-08-11',
            create_user=self.user,
            delete_time=0,
        )
        self.project = Project.objects.create(
            name='关联测试项目',
            code='PROJECT-CTX-001',
            customer=self.customer,
            contract=self.customer_contract,
            creator=self.user,
        )

    def test_customer_context_returns_reusable_related_documents(self):
        from apps.common.business_context import get_business_context

        context = get_business_context(self.user, 'customer', self.customer.id)

        self.assertEqual(context['customer']['id'], self.customer.id)
        self.assertEqual(context['customer']['address'], '深圳市南山区科技园')
        self.assertEqual(context['related']['customer_contracts'][0]['id'], self.customer_contract.id)
        self.assertEqual(context['related']['sales_contracts'][0]['id'], self.sales_contract.id)
        self.assertEqual(context['related']['orders'][0]['id'], self.order.id)
        self.assertEqual(context['related']['projects'][0]['id'], self.project.id)

    def test_source_context_preserves_contract_model_type(self):
        from apps.common.business_context import get_business_context

        customer_contract_context = get_business_context(
            self.user, 'customer_contract', self.customer_contract.id
        )
        sales_contract_context = get_business_context(
            self.user, 'sales_contract', self.sales_contract.id
        )

        self.assertEqual(customer_contract_context['contract']['model'], 'customer_contract')
        self.assertEqual(customer_contract_context['contract']['id'], self.customer_contract.id)
        self.assertEqual(sales_contract_context['contract']['model'], 'sales_contract')
        self.assertEqual(sales_contract_context['contract']['id'], self.sales_contract.id)

    def test_order_and_project_context_share_customer_and_contract(self):
        from apps.common.business_context import get_business_context

        order_context = get_business_context(self.user, 'customer_order', self.order.id)
        project_context = get_business_context(self.user, 'project', self.project.id)

        self.assertEqual(order_context['customer']['id'], self.customer.id)
        self.assertEqual(order_context['contract']['id'], self.customer_contract.id)
        self.assertEqual(project_context['customer']['id'], self.customer.id)
        self.assertEqual(project_context['contract']['id'], self.customer_contract.id)

    def test_context_rejects_unknown_or_inaccessible_source(self):
        from apps.common.business_context import BusinessContextError, get_business_context

        with self.assertRaises(BusinessContextError):
            get_business_context(self.user, 'unknown', 1)
        with self.assertRaises(BusinessContextError):
            get_business_context(self.user, 'customer', 999999)

    def test_business_context_api_returns_context_and_validation_error(self):
        self.client.force_login(self.user)
        url = reverse('common:business_context')

        response = self.client.get(url, {
            'source_type': 'customer',
            'source_id': self.customer.id,
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['data']['customer']['id'], self.customer.id)

        response = self.client.get(url, {'source_type': 'invalid', 'source_id': 1})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()['code'], 1)

