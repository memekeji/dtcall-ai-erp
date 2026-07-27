from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from apps.crm.models import CRMAuditLog, Lead, Opportunity, OpportunityStage, SalesPipeline
from apps.customer.models import Contact, Customer
from apps.department.models import Department


User = get_user_model()


class CRMLeadLifecycleServiceTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(username='lead-owner', password='password', did=7)
        self.department = Department.objects.create(name='线索销售部')
        self.pipeline = SalesPipeline.objects.create(code='lead-default', name='线索默认流程')
        self.stage = OpportunityStage.objects.create(
            pipeline=self.pipeline,
            code='discovery',
            name='需求发现',
            probability=Decimal('20.00'),
        )

    def create_lead(self, **overrides):
        values = {
            'company_name': '杭州 示例科技有限公司',
            'contact_name': ' 王 小明 ',
            'phone': '138 0013-8000',
            'email': 'SALES@Example.COM',
        }
        values.update(overrides)
        return Lead.objects.create(**values)

    def test_normalize_lead_returns_normalized_values_without_changing_source(self):
        from apps.customer.crm.services import normalize_lead

        lead = Lead(
            company_name='杭州 示例科技有限公司',
            contact_name=' 王 小明 ',
            phone='138 0013-8000',
            email=' SALES@Example.COM ',
        )
        identity = normalize_lead(lead)

        self.assertEqual(identity.phone, '13800138000')
        self.assertEqual(identity.email, 'sales@example.com')
        self.assertEqual(identity.company_name, '杭州示例科技有限公司')
        self.assertEqual(identity.contact_name, '王小明')
        self.assertEqual(lead.phone, '138 0013-8000')
        self.assertEqual(lead.email, ' SALES@Example.COM ')

    def test_find_duplicates_uses_normalized_identity_and_excludes_self_and_deleted(self):
        from apps.customer.crm.services import find_lead_duplicates

        source = self.create_lead()
        phone_match = self.create_lead(company_name='另一家公司', contact_name='李四', phone='13800138000', email='')
        email_match = self.create_lead(company_name='再一家公司', contact_name='赵六', phone='13900000000', email='sales@example.com')
        company_contact_match = self.create_lead(company_name='杭州示例科技有限公司', contact_name='王小明', phone='13700000000', email='other@example.com')
        removed = self.create_lead(company_name='杭州示例科技有限公司', contact_name='王小明', phone='13600000000', email='removed@example.com')
        removed.soft_delete()

        duplicate_ids = set(find_lead_duplicates(source).values_list('id', flat=True))

        self.assertEqual(duplicate_ids, {phone_match.id, email_match.id, company_contact_match.id})
        self.assertNotIn(source.id, duplicate_ids)
        self.assertNotIn(removed.id, duplicate_ids)

    def test_assign_lead_locks_sets_owner_department_and_tracks_activity_without_response(self):
        from apps.customer.crm.services import assign_lead

        lead = self.create_lead()
        now = timezone.now().replace(microsecond=0)
        assigned = assign_lead(lead.id, owner=self.owner, department=self.department, now=now)

        self.assertEqual(assigned.owner, self.owner)
        self.assertEqual(assigned.department, self.department)
        self.assertEqual(assigned.status, Lead.Status.ASSIGNED)
        self.assertEqual(assigned.last_activity_at, now)
        self.assertIsNone(assigned.first_response_at)

    def test_status_transition_tracks_sla_and_requires_invalid_reason(self):
        from apps.customer.crm.services import LeadStateTransitionError, change_lead_status

        lead = self.create_lead()
        contacted_at = timezone.now().replace(microsecond=0)
        contacted = change_lead_status(lead.id, Lead.Status.CONTACTED, now=contacted_at)
        self.assertEqual(contacted.first_response_at, contacted_at)
        self.assertEqual(contacted.last_activity_at, contacted_at)

        later = contacted_at + timedelta(minutes=5)
        nurturing = change_lead_status(contacted.id, Lead.Status.NURTURING, now=later)
        self.assertEqual(nurturing.first_response_at, contacted_at)
        self.assertEqual(nurturing.last_activity_at, later)
        with self.assertRaises(LeadStateTransitionError):
            change_lead_status(nurturing.id, Lead.Status.INVALID)
        invalid = change_lead_status(nurturing.id, Lead.Status.INVALID, invalid_reason='明确无采购计划')
        self.assertEqual(invalid.invalid_reason, '明确无采购计划')
        with self.assertRaises(LeadStateTransitionError):
            change_lead_status(invalid.id, Lead.Status.NEW)

    def test_conversion_is_idempotent_and_creates_audited_customer_and_contact(self):
        from apps.customer.crm.services import convert_lead

        lead = self.create_lead(status=Lead.Status.QUALIFIED)
        first = convert_lead(lead.id, actor=self.owner)
        second = convert_lead(lead.id, actor=self.owner)

        self.assertEqual(first, second)
        self.assertEqual(first.lead.status, Lead.Status.CONVERTED)
        self.assertEqual(first.customer.name, '杭州 示例科技有限公司')
        self.assertEqual(first.contact.customer_id, first.customer.id)
        self.assertEqual(first.contact.phone, '13800138000')
        self.assertEqual(first.contact.email, 'sales@example.com')
        self.assertIsNone(first.opportunity)
        audit = CRMAuditLog.objects.get(action='lead_converted', object_id=str(lead.id))
        self.assertEqual(audit.actor, self.owner)
        self.assertEqual(audit.after_data['customer_id'], first.customer.id)
        self.assertEqual(CRMAuditLog.objects.filter(action='lead_converted').count(), 1)

    def test_conversion_requires_qualified_lead(self):
        from apps.customer.crm.services import LeadConversionError, convert_lead

        lead = self.create_lead()

        with self.assertRaises(LeadConversionError):
            convert_lead(lead.id, actor=self.owner)
        self.assertFalse(Customer.objects.filter(delete_time=0).exists())

    def test_conversion_reuses_matching_customer_and_contact(self):
        from apps.customer.crm.services import convert_lead

        customer = Customer.objects.create(name='杭州示例科技有限公司', belong_uid=self.owner.id)
        contact = Contact.objects.create(
            customer=customer,
            contact_person='王小明',
            phone='13800138000',
            email='sales@example.com',
        )
        lead = self.create_lead(status=Lead.Status.QUALIFIED)

        result = convert_lead(lead.id, actor=self.owner)

        self.assertEqual(result.customer_id, customer.id)
        self.assertEqual(result.contact_id, contact.id)
        self.assertEqual(Customer.objects.filter(delete_time=0).count(), 1)
        self.assertEqual(Contact.objects.filter(customer=customer).count(), 1)

    def test_conversion_creates_optional_initial_opportunity_with_model_objects(self):
        from apps.customer.crm.services import InitialOpportunity, convert_lead

        lead = self.create_lead(status=Lead.Status.QUALIFIED)
        result = convert_lead(
            lead.id,
            actor=self.owner,
            initial_opportunity=InitialOpportunity(
                name='示例科技年度采购',
                pipeline=self.pipeline,
                stage=self.stage,
                amount=Decimal('120000.00'),
            ),
        )

        self.assertIsInstance(result.opportunity, Opportunity)
        self.assertEqual(result.opportunity.customer_id, result.customer_id)
        self.assertEqual(result.opportunity.primary_contact_id, result.contact_id)
        self.assertEqual(result.opportunity.source_lead_id, lead.id)
        self.assertEqual(result.opportunity.owner_id, self.owner.id)
        self.assertEqual(result.opportunity.department_id, self.department.id if result.lead.department_id else None)
        self.assertEqual(result.opportunity.pipeline_id, self.pipeline.id)
        self.assertEqual(result.opportunity.stage_id, self.stage.id)

    def test_conversion_rolls_back_every_write_when_opportunity_creation_fails(self):
        from apps.customer.crm.services import InitialOpportunity, convert_lead

        lead = self.create_lead(status=Lead.Status.QUALIFIED)
        with patch('apps.customer.crm.services.Opportunity.objects.create', side_effect=RuntimeError('模拟商机写入失败')):
            with self.assertRaises(RuntimeError):
                convert_lead(
                    lead.id,
                    actor=self.owner,
                    initial_opportunity=InitialOpportunity(
                        name='应当回滚的商机', pipeline=self.pipeline, stage=self.stage,
                    ),
                )

        lead.refresh_from_db()
        self.assertEqual(lead.status, Lead.Status.QUALIFIED)
        self.assertIsNone(lead.converted_customer_id)
        self.assertEqual(Customer.objects.filter(delete_time=0).count(), 0)
        self.assertEqual(Contact.objects.count(), 0)
        self.assertFalse(CRMAuditLog.objects.filter(action='lead_converted').exists())
