import json

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.test.client import RequestFactory
from django.urls import reverse

from apps.crm.models import CampaignMember, MarketingCampaign
from apps.customer import crm_views
from apps.customer.models import Contact, Customer


User = get_user_model()


class CRMCampaignViewTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.owner = User.objects.create_user(username='campaign-view-owner', password='password')
        self.other = User.objects.create_user(username='campaign-view-other', password='password')
        self.customer = Customer.objects.create(name='活动界面客户', belong_uid=self.owner.id)
        Contact.objects.create(
            customer=self.customer, contact_person='采购联系人',
            email='buyer@example.com', phone='13800138001', is_primary=True,
        )
        self.visible_campaign = MarketingCampaign.objects.create(
            name='可见活动', channel='email', status='active', content_template='您好',
            owner=self.owner, created_by=self.owner,
        )
        self.hidden_campaign = MarketingCampaign.objects.create(
            name='隐藏活动', channel='email', status='active', content_template='您好',
            owner=self.other, created_by=self.other,
        )

    def _request(self, method, url, data=None):
        request = getattr(self.factory, method)(
            url, data=json.dumps(data or {}), content_type='application/json'
        ) if method == 'post' else getattr(self.factory, method)(url)
        request.user = self.owner
        return request

    def test_campaign_list_is_scoped_to_current_owner(self):
        response = crm_views.crm_campaign_list(self._request('get', reverse('customer:crm_campaign_list')))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.visible_campaign.name)
        self.assertNotContains(response, self.hidden_campaign.name)

    def test_create_audience_and_queue_are_operable_from_views(self):
        create_response = crm_views.crm_campaign_create(self._request(
            'post', reverse('customer:crm_campaign_create'), {
                'name': '界面新建活动', 'channel': 'email', 'status': 'active',
                'content_template': '您好，欢迎了解方案。', 'objective': '培育',
            }
        ))
        campaign_id = json.loads(create_response.content)['data']['id']
        audience_response = crm_views.crm_campaign_build_audience(self._request(
            'post', reverse('customer:crm_campaign_build_audience', args=[campaign_id])
        ), campaign_id)
        queue_response = crm_views.crm_campaign_queue_delivery(self._request(
            'post', reverse('customer:crm_campaign_queue_delivery', args=[campaign_id])
        ), campaign_id)

        self.assertEqual(create_response.status_code, 201)
        self.assertEqual(json.loads(audience_response.content)['data']['member_count'], 1)
        self.assertEqual(json.loads(queue_response.content)['data']['queued_count'], 1)
        self.assertTrue(CampaignMember.objects.filter(campaign_id=campaign_id, status='queued').exists())

    def test_campaign_actions_reject_other_owners_campaign(self):
        response = crm_views.crm_campaign_build_audience(self._request(
            'post', reverse('customer:crm_campaign_build_audience', args=[self.hidden_campaign.id])
        ), self.hidden_campaign.id)

        self.assertEqual(response.status_code, 404)
