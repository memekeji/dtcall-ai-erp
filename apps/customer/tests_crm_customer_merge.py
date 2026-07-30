from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from apps.crm.models import (
    CRMEvent,
    CRMAuditLog,
    CustomerTeamMember,
    OpportunityStage,
    SalesActivity,
    SalesPipeline,
    SalesTask,
)
from apps.customer.crm.services import create_opportunity
from apps.customer.models import (
    Contact,
    Customer,
    CustomerContract,
    CustomerInvoice,
    CustomerOrder,
    FollowRecord,
)


User = get_user_model()


class CRMCustomerMergeTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(username='merge-owner', password='password')
        self.collaborator = User.objects.create_user(username='merge-collaborator', password='password')
        self.primary = Customer.objects.create(
            name='主客户', belong_uid=self.owner.id, address='主客户地址'
        )
        self.duplicate = Customer.objects.create(
            name='重复客户', belong_uid=self.owner.id, address='重复客户最新地址'
        )
        self.primary_contact = Contact.objects.create(
            customer=self.primary, contact_person='主联系人', phone='13800000001', is_primary=True
        )
        self.duplicate_contact = Contact.objects.create(
            customer=self.duplicate, contact_person='重复联系人', phone='13800000002', is_primary=True
        )
        CustomerTeamMember.objects.create(
            customer=self.primary, user=self.collaborator, role='sales', can_edit=False
        )
        CustomerTeamMember.objects.create(
            customer=self.duplicate, user=self.collaborator, role='success', can_edit=True
        )
        self.pipeline = SalesPipeline.objects.create(code='merge-pipeline', name='客户合并流程')
        self.stage = OpportunityStage.objects.create(
            pipeline=self.pipeline, code='discovery', name='发现', sort_order=1, probability=Decimal('20')
        )
        self.opportunity = create_opportunity(
            customer=self.duplicate, primary_contact=self.duplicate_contact,
            pipeline=self.pipeline, stage=self.stage, owner=self.owner,
            name='重复客户商机', amount=Decimal('20000.00'),
            expected_close_date=date.today() + timedelta(days=20), actor=self.owner,
        )
        SalesActivity.objects.create(
            activity_type='visit', subject='重复客户拜访', customer=self.duplicate,
            opportunity=self.opportunity, occurred_at=timezone.now(), owner=self.owner,
        )
        SalesTask.objects.create(
            title='重复客户待办', customer=self.duplicate, opportunity=self.opportunity,
            owner=self.owner, due_at=timezone.now() + timedelta(days=1),
        )
        FollowRecord.objects.create(
            customer=self.duplicate, follow_type='phone', content='历史跟进', follow_user=self.owner
        )
        CustomerOrder.objects.create(
            customer=self.duplicate, order_number='MERGE-ORDER-001', product_name='服务',
            amount=Decimal('20000.00'), order_date=date.today(), create_user=self.owner,
        )
        CustomerContract.objects.create(
            customer=self.duplicate, contract_number='MERGE-CONTRACT-001', name='服务合同',
            amount=Decimal('20000.00'), sign_date=date.today(), create_user=self.owner,
        )
        CustomerInvoice.objects.create(
            customer=self.duplicate, invoice_number='MERGE-INVOICE-001', amount=Decimal('20000.00'),
            tax_amount=Decimal('2600.00'), invoice_date=date.today(), create_user=self.owner,
        )

    def test_merge_migrates_operational_relations_and_preserves_audit_record(self):
        from apps.customer.crm.customer_merge import merge_customers
        from apps.crm.models import CustomerMergeRecord, Opportunity

        record = merge_customers(
            primary_customer=self.primary,
            merged_customer=self.duplicate,
            actor=self.owner,
            field_decisions={'address': 'merged'},
        )

        self.primary.refresh_from_db()
        self.duplicate.refresh_from_db()
        self.opportunity.refresh_from_db()
        self.assertEqual(self.primary.address, '重复客户最新地址')
        self.assertGreater(self.duplicate.delete_time, 0)
        self.assertEqual(Contact.objects.get(pk=self.duplicate_contact.pk).customer, self.primary)
        self.assertFalse(Contact.objects.get(pk=self.duplicate_contact.pk).is_primary)
        self.assertEqual(FollowRecord.objects.get(customer=self.primary).content, '历史跟进')
        self.assertEqual(CustomerOrder.objects.get(order_number='MERGE-ORDER-001').customer, self.primary)
        self.assertEqual(CustomerContract.objects.get(contract_number='MERGE-CONTRACT-001').customer, self.primary)
        self.assertEqual(CustomerInvoice.objects.get(invoice_number='MERGE-INVOICE-001').customer, self.primary)
        self.assertEqual(self.opportunity.customer, self.primary)
        self.assertEqual(self.opportunity.primary_contact, self.duplicate_contact)
        self.assertEqual(SalesActivity.objects.get(subject='重复客户拜访').customer, self.primary)
        self.assertEqual(SalesTask.objects.get(title='重复客户待办').customer, self.primary)
        member = CustomerTeamMember.active.get(customer=self.primary, user=self.collaborator)
        self.assertTrue(member.can_edit)
        self.assertEqual(record.relation_counts['opportunities'], 1)
        self.assertEqual(CustomerMergeRecord.objects.count(), 1)
        self.assertTrue(CRMEvent.objects.filter(
            event_type='customer.merged', aggregate_id=str(record.id)
        ).exists())
        self.assertTrue(CRMAuditLog.objects.filter(
            action='customer_merged', object_id=str(record.id)
        ).exists())

    def test_merge_is_idempotent_for_the_same_duplicate_customer(self):
        from apps.customer.crm.customer_merge import merge_customers
        from apps.crm.models import CustomerMergeRecord

        first = merge_customers(
            primary_customer=self.primary, merged_customer=self.duplicate, actor=self.owner
        )
        second = merge_customers(
            primary_customer=self.primary, merged_customer=self.duplicate, actor=self.owner
        )

        self.assertEqual(first.id, second.id)
        self.assertEqual(CustomerMergeRecord.objects.count(), 1)
        self.assertEqual(CRMEvent.objects.filter(event_type='customer.merged').count(), 1)

