from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase

from apps.customer.models import Contact, Customer


User = get_user_model()


class CRMCommercialExtensionTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(username='commercial-owner', password='password')
        self.customer = Customer.objects.create(name='商业扩展客户', belong_uid=self.owner.id)
        self.contact = Contact.objects.create(
            customer=self.customer, contact_person='采购负责人', email='buyer@example.com'
        )

    def test_portal_token_is_stored_as_digest_and_can_be_verified_once_created(self):
        from apps.customer.crm.commercial import issue_portal_access, verify_portal_access
        from apps.crm.models import CustomerPortalAccess

        access, token = issue_portal_access(
            contact=self.contact, actor=self.owner,
            scopes=['quotes.read', 'orders.read'], expires_at=date.today() + timedelta(days=7),
        )

        self.assertNotEqual(access.token_digest, token)
        self.assertEqual(verify_portal_access(token=token).id, access.id)
        self.assertEqual(CustomerPortalAccess.objects.count(), 1)

    def test_territory_quota_partner_and_journey_have_auditable_lifecycle(self):
        from apps.customer.crm.commercial import (
            advance_journey_enrollment,
            enroll_customer_in_journey,
            register_partner_referral,
            record_quota_attainment,
        )
        from apps.crm.models import (
            MarketingJourney,
            MarketingJourneyStep,
            PartnerAccount,
            SalesQuota,
            SalesTerritory,
        )

        territory = SalesTerritory.objects.create(name='华东', code='EAST', owner=self.owner)
        quota = SalesQuota.objects.create(
            owner=self.owner, territory=territory, period_start=date.today().replace(day=1),
            period_end=date.today() + timedelta(days=30), target_amount=Decimal('100000.00'),
        )
        record_quota_attainment(quota=quota, amount=Decimal('25000.00'), actor=self.owner)
        quota.refresh_from_db()
        self.assertEqual(quota.attained_amount, Decimal('25000.00'))

        partner = PartnerAccount.objects.create(name='区域伙伴', partner_type='reseller', owner=self.owner)
        referral = register_partner_referral(partner=partner, customer=self.customer, actor=self.owner)
        self.assertEqual(referral.status, 'registered')

        journey = MarketingJourney.objects.create(name='新品培育', status='active', owner=self.owner)
        MarketingJourneyStep.objects.create(journey=journey, step_no=1, action_type='task', config={'title': '跟进新品方案'})
        enrollment = enroll_customer_in_journey(journey=journey, customer=self.customer, actor=self.owner)
        advanced = advance_journey_enrollment(enrollment=enrollment, actor=self.owner)
        self.assertEqual(advanced.status, 'completed')
