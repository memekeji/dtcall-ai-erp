from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase

from apps.crm.models import (
    CRMAuditLog, CRMImmutableError, OpportunityStage, Quote, QuoteVersion, SalesPipeline,
)
from apps.customer.crm.services import create_opportunity
from apps.customer.models import Customer, CustomerContract, CustomerOrder
from apps.department.models import Department


User = get_user_model()


class CRMQuoteLifecycleTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(username='quote-owner', password='password')
        self.approver = User.objects.create_user(username='quote-approver', password='password')
        self.department = Department.objects.create(name='报价销售部')
        self.customer = Customer.objects.create(name='报价客户', belong_uid=self.owner.id)
        self.pipeline = SalesPipeline.objects.create(code='quote-sales', name='报价流程')
        self.stage = OpportunityStage.objects.create(
            pipeline=self.pipeline, code='proposal', name='方案报价', sort_order=1,
            probability=Decimal('60.00'),
        )
        self.opportunity = create_opportunity(
            customer=self.customer, pipeline=self.pipeline, stage=self.stage,
            owner=self.owner, department=self.department, name='年度平台采购', actor=self.owner,
        )

    def create_quote(self):
        from apps.customer.crm.services import create_quote
        return create_quote(self.opportunity.id, actor=self.owner, valid_until=date.today() + timedelta(days=30))

    def test_line_totals_tax_discount_and_margin_boundaries(self):
        from apps.customer.crm.services import QuoteLifecycleError, add_quote_line

        quote = self.create_quote()
        line = add_quote_line(
            quote.id, actor=self.owner, product_name='企业版授权', quantity=Decimal('2'),
            unit_price=Decimal('100.00'), cost_price=Decimal('60.00'),
            discount_rate=Decimal('10.00'), tax_rate=Decimal('13.00'),
        )
        quote.refresh_from_db()

        self.assertEqual(line.subtotal, Decimal('200.00'))
        self.assertEqual(line.discount_amount, Decimal('20.00'))
        self.assertEqual(line.tax_amount, Decimal('23.40'))
        self.assertEqual(line.line_total, Decimal('203.40'))
        self.assertEqual(quote.total_amount, Decimal('203.40'))
        with self.assertRaises(QuoteLifecycleError):
            add_quote_line(quote.id, actor=self.owner, product_name='越界折扣', discount_rate=Decimal('101'))
        with self.assertRaises(QuoteLifecycleError):
            add_quote_line(quote.id, actor=self.owner, product_name='亏损报价', unit_price=Decimal('50'), cost_price=Decimal('60'))

    def test_submit_approval_and_rejection_preserve_immutable_versions(self):
        from apps.customer.crm.services import (
            add_quote_line,
            approve_quote,
            reject_quote,
            submit_quote,
        )

        quote = self.create_quote()
        add_quote_line(quote.id, actor=self.owner, product_name='实施服务', unit_price=Decimal('1000'))
        submitted = submit_quote(quote.id, actor=self.owner)
        version = QuoteVersion.objects.get(quote=quote, version_no=1)

        self.assertEqual(submitted.status, 'submitted')
        self.assertEqual(submitted.approval_status, 'pending')
        self.assertEqual(version.snapshot['total_amount'], '1000.00')
        rejected = reject_quote(quote.id, actor=self.approver, reason='需要补充付款条件')
        rejected.refresh_from_db()
        self.assertEqual(rejected.status, 'rejected')
        self.assertEqual(rejected.approval_status, 'rejected')
        self.assertEqual(QuoteVersion.objects.get(pk=version.pk).snapshot['total_amount'], '1000.00')

        revised = approve_quote(quote.id, actor=self.approver)
        self.assertEqual(revised.status, 'rejected')

    def test_approved_quote_can_be_accepted_and_converted_idempotently(self):
        from apps.customer.crm.services import (
            accept_quote,
            add_quote_line,
            approve_quote,
            convert_accepted_quote,
            submit_quote,
        )

        quote = self.create_quote()
        add_quote_line(quote.id, actor=self.owner, product_name='订阅服务', quantity=Decimal('3'), unit_price=Decimal('300'))
        submit_quote(quote.id, actor=self.owner)
        approve_quote(quote.id, actor=self.approver)
        accepted = accept_quote(quote.id, actor=self.owner)
        first_contract, first_order = convert_accepted_quote(accepted.id, actor=self.owner)
        second_contract, second_order = convert_accepted_quote(accepted.id, actor=self.owner)

        self.assertEqual(accepted.status, 'accepted')
        self.assertEqual(first_contract.id, second_contract.id)
        self.assertEqual(first_order.id, second_order.id)
        self.assertEqual(first_contract.amount, Decimal('900.00'))
        self.assertEqual(first_order.amount, Decimal('900.00'))
        self.assertEqual(CustomerContract.objects.filter(contract_number=f'CRM-Q-{quote.id}').count(), 1)
        self.assertEqual(CustomerOrder.objects.filter(order_number=f'CRM-Q-{quote.id}').count(), 1)
        self.assertTrue(CRMAuditLog.objects.filter(action='quote_converted').exists())

    def test_quote_services_reject_unapproved_acceptance_and_direct_line_change_after_submission(self):
        from apps.customer.crm.services import QuoteLifecycleError, accept_quote, add_quote_line, submit_quote

        quote = self.create_quote()
        add_quote_line(quote.id, actor=self.owner, product_name='软件服务', unit_price=Decimal('100'))
        with self.assertRaises(QuoteLifecycleError):
            accept_quote(quote.id, actor=self.owner)
        submit_quote(quote.id, actor=self.owner)
        with self.assertRaises(QuoteLifecycleError):
            add_quote_line(quote.id, actor=self.owner, product_name='禁止修改', unit_price=Decimal('100'))

    def test_submitted_quote_line_cannot_be_changed_through_model_instance(self):
        from apps.customer.crm.services import add_quote_line, submit_quote

        quote = self.create_quote()
        line = add_quote_line(quote.id, actor=self.owner, product_name='不可变服务', unit_price=Decimal('100'))
        submit_quote(quote.id, actor=self.owner)
        line.quantity = Decimal('2')
        with self.assertRaises(CRMImmutableError):
            line.save()

    def test_cpq_policy_blocks_quote_until_commercial_approval_is_decided(self):
        from apps.crm.models import CPQApproval, CPQApprovalPolicy
        from apps.customer.crm.commercial import decide_cpq_approval
        from apps.customer.crm.services import (
            QuoteLifecycleError, add_quote_line, approve_quote, submit_quote,
        )

        CPQApprovalPolicy.objects.create(
            name='高折扣审批', min_discount_rate=Decimal('15.00'),
            min_margin_rate=Decimal('20.00'), approver=self.approver,
        )
        quote = self.create_quote()
        add_quote_line(
            quote.id, actor=self.owner, product_name='高级订阅',
            unit_price=Decimal('1000.00'), list_price=Decimal('1000.00'),
            cost_price=Decimal('500.00'), discount_rate=Decimal('20.00'),
        )

        submit_quote(quote.id, actor=self.owner)
        approval = CPQApproval.objects.get(quote=quote)
        self.assertEqual(approval.status, 'pending')
        with self.assertRaises(QuoteLifecycleError):
            approve_quote(quote.id, actor=self.approver)

        decide_cpq_approval(approval=approval, actor=self.approver, decision='approved')
        approved = approve_quote(quote.id, actor=self.approver)
        self.assertEqual(approved.status, 'approved')

    def test_rejected_quote_can_open_a_new_editable_version_without_changing_prior_snapshot(self):
        from apps.customer.crm.services import (
            add_quote_line,
            reject_quote,
            revise_rejected_quote,
            submit_quote,
        )

        quote = self.create_quote()
        add_quote_line(quote.id, actor=self.owner, product_name='第一版方案', unit_price=Decimal('800'))
        submit_quote(quote.id, actor=self.owner)
        snapshot = QuoteVersion.objects.get(quote=quote, version_no=1).snapshot
        reject_quote(quote.id, actor=self.approver, reason='补充范围说明')
        revised = revise_rejected_quote(quote.id, actor=self.owner)

        self.assertEqual(revised.status, 'draft')
        self.assertEqual(revised.version_no, 2)
        self.assertEqual(QuoteVersion.objects.get(quote=quote, version_no=1).snapshot, snapshot)
        add_quote_line(revised.id, actor=self.owner, product_name='第二版服务', unit_price=Decimal('200'))
