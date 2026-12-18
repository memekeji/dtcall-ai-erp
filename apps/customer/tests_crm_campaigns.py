from django.contrib.auth import get_user_model
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext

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

    def test_audience_select_query_count_does_not_grow_with_contact_count(self):
        from apps.customer.crm.campaigns import build_campaign_audience, create_campaign

        small_owner = User.objects.create_user(username='campaign-small-owner', password='password')
        large_owner = User.objects.create_user(username='campaign-large-owner', password='password')
        small_campaign = create_campaign(
            name='少量受众', channel='email', owner=small_owner,
            content_template='测试内容', audience_filter={'province': 'SH'},
        )
        large_campaign = create_campaign(
            name='较多受众', channel='email', owner=large_owner,
            content_template='测试内容', audience_filter={'province': 'BJ'},
        )
        for index in range(2):
            customer = Customer.objects.create(
                name=f'少量受众客户{index}', belong_uid=small_owner.id, province='SH',
            )
            Contact.objects.create(
                customer=customer, contact_person=f'小组联系人{index}',
                email=f'small{index}@example.test',
            )
        for index in range(8):
            customer = Customer.objects.create(
                name=f'批量受众客户{index}', belong_uid=large_owner.id, province='BJ',
            )
            Contact.objects.create(
                customer=customer, contact_person=f'联系人{index}',
                phone=f'1390000000{index}',
            )

        with CaptureQueriesContext(connection) as small_queries:
            small_members = build_campaign_audience(campaign=small_campaign)
        with CaptureQueriesContext(connection) as large_queries:
            large_members = build_campaign_audience(campaign=large_campaign)

        small_selects = [query for query in small_queries.captured_queries
                         if query['sql'].lstrip().upper().startswith('SELECT')]
        large_selects = [query for query in large_queries.captured_queries
                         if query['sql'].lstrip().upper().startswith('SELECT')]
        self.assertEqual(len(small_members), 2)
        self.assertEqual(len(large_members), 8)
        self.assertEqual(len(small_selects), len(large_selects),
                         [query['sql'] for query in large_queries.captured_queries])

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
