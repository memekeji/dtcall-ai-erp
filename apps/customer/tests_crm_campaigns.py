from django.contrib.auth import get_user_model
from django.test import TestCase

from apps.crm.models import CRMEvent
from apps.customer.models import Contact, Customer


User = get_user_model()


class CRMCampaignTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(username='campaign-owner', password='password')
        self.other = User.objects.create_user(username='campaign-other', password='password')
        self.visible_customer = Customer.objects.create(name='活动可见客户', belong_uid=self.owner.id)
        self.visible_contact = Contact.objects.create(
            customer=self.visible_customer, contact_person='可触达联系人',
            phone='13800138001', email='visible@example.com', is_primary=True,
        )
        self.suppressed_customer = Customer.objects.create(name='退订客户', belong_uid=self.owner.id)
        self.suppressed_contact = Contact.objects.create(
            customer=self.suppressed_customer, contact_person='退订联系人',
            phone='13800138002', email='suppressed@example.com', is_primary=True,
        )
        self.hidden_customer = Customer.objects.create(name='活动隐藏客户', belong_uid=self.other.id)
        Contact.objects.create(
            customer=self.hidden_customer, contact_person='隐藏联系人',
            phone='13800138003', email='hidden@example.com', is_primary=True,
        )

    def test_campaign_audience_respects_scope_and_contact_suppression(self):
        from apps.customer.crm.campaigns import (
            create_campaign,
            build_campaign_audience,
            set_contact_preference,
        )
        from apps.crm.models import CampaignMember

        campaign = create_campaign(
            name='新品培育邮件', channel='email', owner=self.owner, created_by=self.owner,
            content_template='您好，了解新品方案。', objective='培育高意向客户',
        )
        set_contact_preference(
            contact=self.suppressed_contact, channel='email', status='opted_out',
            actor=self.owner, reason='客户退订',
        )

        members = build_campaign_audience(campaign=campaign, actor=self.owner)

        self.assertEqual(len(members), 2)
        visible = CampaignMember.objects.get(campaign=campaign, contact=self.visible_contact)
        suppressed = CampaignMember.objects.get(campaign=campaign, contact=self.suppressed_contact)
        self.assertEqual(visible.status, 'pending')
        self.assertEqual(suppressed.status, 'suppressed')
        self.assertEqual(suppressed.suppression_reason, '客户退订')
        self.assertFalse(CampaignMember.objects.filter(
            campaign=campaign, customer=self.hidden_customer
        ).exists())

    def test_delivery_queue_is_idempotent_and_never_claims_provider_success(self):
        from apps.customer.crm.campaigns import (
            build_campaign_audience,
            create_campaign,
            queue_campaign_delivery,
        )
        from apps.crm.models import CampaignMember

        campaign = create_campaign(
            name='短信提醒', channel='sms', owner=self.owner, created_by=self.owner,
            content_template='您的专属顾问将联系您。', objective='会议邀约', status='active',
        )
        build_campaign_audience(campaign=campaign, actor=self.owner)

        first = queue_campaign_delivery(campaign=campaign, actor=self.owner)
        second = queue_campaign_delivery(campaign=campaign, actor=self.owner)

        self.assertEqual(len(first), 2)
        self.assertEqual(second, [])
        self.assertEqual(CampaignMember.objects.filter(
            campaign=campaign, status='queued'
        ).count(), 2)
        self.assertEqual(CampaignMember.objects.filter(
            campaign=campaign, status='sent'
        ).count(), 0)
        self.assertEqual(CRMEvent.objects.filter(
            event_type='marketing_campaign.delivery_requested'
        ).count(), 2)

