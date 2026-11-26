from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.test.client import RequestFactory
from django.urls import reverse
from django.utils import timezone

from apps.crm.models import CRMEvent, CRMAuditLog, SalesActivity, SalesTask
from apps.customer.models import Customer, CustomerContract, CustomerOrder
from apps.finance.models import AccountsReceivable
from apps.customer import crm_views


User = get_user_model()


class CRMCustomerSuccessTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.owner = User.objects.create_user(
            username='customer-success-owner', password='password'
        )
        self.other = User.objects.create_user(
            username='customer-success-other', password='password'
        )
        self.customer = Customer.objects.create(
            name='客户成功示例', belong_uid=self.owner.id, principal=self.owner
        )
        self.contract = CustomerContract.objects.create(
            customer=self.customer,
            contract_number='CS-RENEW-001',
            name='年度服务合同',
            amount=Decimal('120000.00'),
            sign_date=date.today() - timedelta(days=300),
            end_date=date.today() + timedelta(days=45),
            status='executing',
            create_user=self.owner,
        )

    def test_health_snapshot_combines_engagement_delivery_and_finance_risk(self):
        from apps.customer.crm.customer_success import snapshot_customer_health

        SalesActivity.objects.create(
            activity_type='meeting', subject='季度业务回顾', customer=self.customer,
            occurred_at=timezone.now() - timedelta(days=2), owner=self.owner,
            created_by=self.owner,
        )
        CustomerOrder.objects.create(
            customer=self.customer, order_number='CS-ORDER-001', product_name='服务包',
            amount=Decimal('120000.00'), order_date=date.today() - timedelta(days=200),
            status='completed', create_user=self.owner,
        )
        AccountsReceivable.objects.create(
            code='AR-CS-001', customer_id=self.customer.id,
            amount=Decimal('50000.00'), received_amount=Decimal('10000.00'),
            due_date=date.today() - timedelta(days=10), status='overdue',
        )

        snapshot = snapshot_customer_health(
            self.customer, as_of=date.today(), actor=self.owner
        )

        self.assertEqual(snapshot.score, 65)
        self.assertEqual(snapshot.level, 'risk')
        self.assertEqual(snapshot.factors['recent_activity'], 10)
        self.assertEqual(snapshot.factors['completed_delivery'], 10)
        self.assertEqual(snapshot.factors['overdue_receivable'], -25)
        self.assertEqual(snapshot.facts['overdue_receivable_amount'], '40000.00')

    def test_health_snapshot_is_idempotent_for_customer_and_date(self):
        from apps.customer.crm.customer_success import snapshot_customer_health
        from apps.crm.models import CustomerHealthSnapshot

        first = snapshot_customer_health(self.customer, as_of=date.today())
        second = snapshot_customer_health(self.customer, as_of=date.today())

        self.assertEqual(first.id, second.id)
        self.assertEqual(CustomerHealthSnapshot.objects.count(), 1)

    def test_renewal_generation_creates_one_plan_task_event_and_audit(self):
        from apps.customer.crm.customer_success import generate_renewal_plans
        from apps.crm.models import RenewalPlan

        created = generate_renewal_plans(
            as_of=date.today(), horizon_days=90, lead_days=30, actor=self.owner
        )
        repeated = generate_renewal_plans(
            as_of=date.today(), horizon_days=90, lead_days=30, actor=self.owner
        )

        self.assertEqual(len(created), 1)
        self.assertEqual(repeated, [])
        plan = RenewalPlan.objects.get(contract=self.contract)
        self.assertEqual(plan.customer, self.customer)
        self.assertEqual(plan.renewal_date, self.contract.end_date)
        self.assertEqual(plan.target_amount, self.contract.amount)
        self.assertEqual(plan.owner, self.owner)
        self.assertEqual(plan.task.status, 'pending')
        self.assertEqual(SalesTask.objects.filter(customer=self.customer).count(), 1)
        self.assertTrue(CRMEvent.objects.filter(
            event_type='renewal_plan.created', aggregate_id=str(plan.id)
        ).exists())
        self.assertTrue(CRMAuditLog.objects.filter(
            action='renewal_plan_created', object_id=str(plan.id)
        ).exists())

    def test_customer_success_dashboard_uses_customer_scope(self):
        from apps.customer.crm.customer_success import generate_renewal_plans

        hidden_customer = Customer.objects.create(
            name='不可见客户', belong_uid=self.other.id, principal=self.other
        )
        CustomerContract.objects.create(
            customer=hidden_customer, contract_number='CS-HIDDEN-001',
            name='隐藏合同', amount=Decimal('1000.00'),
            sign_date=date.today(), end_date=date.today() + timedelta(days=30),
            status='executing', create_user=self.other,
        )
        generate_renewal_plans(as_of=date.today(), horizon_days=90)
        request = self.factory.get(reverse('customer:crm_customer_success'))
        request.user = self.owner
        response = crm_views.crm_customer_success(request)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.customer.name)
        self.assertNotContains(response, hidden_customer.name)
