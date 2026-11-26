import json

from django.contrib.auth import get_user_model
from django.conf import settings
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from apps.crm.models import Lead
from apps.department.models import Department


User = get_user_model()
TEST_MIDDLEWARE = [
    middleware for middleware in settings.MIDDLEWARE
    if middleware not in {
        'apps.system.middleware.permission_middleware.PermissionMiddleware',
        'apps.system.middleware.database_setup_middleware.DatabaseSetupMiddleware',
    }
]


@override_settings(MIDDLEWARE=TEST_MIDDLEWARE)
class CRMLeadCenterViewTests(TestCase):
    def setUp(self):
        self.department = Department.objects.create(name='华东销售部')
        self.other_department = Department.objects.create(name='华南销售部')
        self.user = User.objects.create_user(
            username='lead-center-user',
            password='password',
            did=self.department.id,
            auth_did=self.department.id,
            name='线索销售',
        )
        self.assignee = User.objects.create_user(
            username='lead-assignee',
            password='password',
            did=self.department.id,
            name='接单销售',
        )
        self.other_user = User.objects.create_user(
            username='lead-outsider',
            password='password',
            did=self.other_department.id,
            name='其他销售',
        )
        self.client.force_login(self.user)

    def create_lead(self, **overrides):
        values = {
            'company_name': '上海示例科技有限公司',
            'contact_name': '王经理',
            'phone': '13800138000',
            'email': 'sales@example.com',
            'owner': self.user,
            'department': self.department,
            'source': '官网咨询',
            'score': 72,
        }
        values.update(overrides)
        return Lead.objects.create(**values)

    def post_json(self, name, payload, *, args=None):
        return self.client.post(
            reverse(name, args=args),
            data=json.dumps(payload),
            content_type='application/json',
        )

    def test_list_page_requires_login_and_has_mobile_safe_markers(self):
        response = self.client.get(reverse('customer:crm_lead_list'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'data-mobile-list')
        self.assertContains(response, '@media (max-width: 768px)')
        self.assertContains(response, 'layui-table')
        self.assertContains(response, 'layui.util.escape')

        self.client.logout()
        anonymous = self.client.get(reverse('customer:crm_lead_list'))
        self.assertEqual(anonymous.status_code, 302)

    def test_list_data_applies_scope_search_status_and_pagination(self):
        visible = self.create_lead(status=Lead.Status.NEW)
        department_visible = self.create_lead(
            company_name='杭州部门线索有限公司',
            phone='13900139000',
            email='department@example.com',
            owner=self.assignee,
            status=Lead.Status.QUALIFIED,
        )
        self.create_lead(
            company_name='隐藏线索有限公司',
            phone='13700137000',
            email='hidden@example.com',
            owner=self.other_user,
            department=self.other_department,
        )

        response = self.client.get(reverse('customer:crm_lead_list_data'), {
            'q': '杭州部门',
            'status': Lead.Status.QUALIFIED,
            'page': 1,
            'limit': 10,
        })

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload['code'], 0)
        self.assertEqual(payload['count'], 1)
        self.assertEqual([row['id'] for row in payload['data']], [department_visible.id])
        self.assertNotEqual(visible.id, department_visible.id)
        self.assertEqual(payload['data'][0]['status_label'], '已确认')
        self.assertEqual(payload['data'][0]['owner_name'], '接单销售')

    def test_create_sets_creator_owner_and_department(self):
        response = self.client.post(reverse('customer:crm_lead_create'), {
            'company_name': '苏州新线索有限公司',
            'contact_name': '赵经理',
            'phone': '13600136000',
            'email': 'new@example.com',
            'source': '展会',
            'score': 65,
        })

        self.assertEqual(response.status_code, 201)
        payload = response.json()
        self.assertEqual(payload['code'], 0)
        lead = Lead.objects.get(pk=payload['data']['id'])
        self.assertEqual(lead.created_by, self.user)
        self.assertEqual(lead.owner, self.user)
        self.assertEqual(lead.department, self.department)

    def test_create_form_keeps_the_chinese_score_label(self):
        response = self.client.get(reverse('customer:crm_lead_create'))

        self.assertContains(response, '>评分<')
        self.assertNotContains(response, '>Score<')

    def test_create_returns_stable_field_error_shape(self):
        response = self.client.post(reverse('customer:crm_lead_create'), {
            'company_name': '',
            'contact_name': '',
            'phone': '',
            'email': '',
            'score': 101,
        })

        self.assertEqual(response.status_code, 400)
        payload = response.json()
        self.assertEqual(payload['code'], 400)
        self.assertEqual(payload['message'], '请检查表单内容')
        self.assertIn('__all__', payload['errors'])
        self.assertIn('score', payload['errors'])
        self.assertIsInstance(payload['errors']['score'], list)

    def test_create_rejects_missing_csrf_token(self):
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.user)

        response = csrf_client.post(reverse('customer:crm_lead_create'), {
            'company_name': '无令牌线索',
            'phone': '13500135000',
        })

        self.assertEqual(response.status_code, 403)
        self.assertFalse(Lead.objects.filter(company_name='无令牌线索').exists())

    def test_edit_and_detail_are_object_scoped(self):
        visible = self.create_lead()
        hidden = self.create_lead(
            company_name='不可见线索有限公司',
            phone='13400134000',
            email='outside@example.com',
            owner=self.other_user,
            department=self.other_department,
        )

        updated = self.client.post(reverse('customer:crm_lead_edit', args=[visible.id]), {
            'company_name': visible.company_name,
            'contact_name': visible.contact_name,
            'phone': visible.phone,
            'email': 'updated@example.com',
            'source': visible.source,
            'score': visible.score,
        })
        denied_edit = self.client.post(reverse('customer:crm_lead_edit', args=[hidden.id]), {
            'company_name': '越权修改',
            'phone': hidden.phone,
        })
        denied_detail = self.client.get(reverse('customer:crm_lead_detail', args=[hidden.id]))

        self.assertEqual(updated.status_code, 200)
        visible.refresh_from_db()
        self.assertEqual(visible.email, 'updated@example.com')
        self.assertEqual(denied_edit.status_code, 404)
        self.assertEqual(denied_edit.json()['code'], 404)
        self.assertEqual(denied_detail.status_code, 404)
        hidden.refresh_from_db()
        self.assertNotEqual(hidden.company_name, '越权修改')

    def test_duplicate_preview_is_scoped_and_excludes_source(self):
        source = self.create_lead()
        visible_duplicate = self.create_lead(
            company_name='另一家可见企业',
            contact_name='李经理',
            email='visible@example.com',
        )
        hidden_duplicate = self.create_lead(
            company_name='另一家隐藏企业',
            contact_name='陈经理',
            email='hidden-duplicate@example.com',
            owner=self.other_user,
            department=self.other_department,
        )

        response = self.client.get(reverse('customer:crm_lead_duplicate_preview'), {
            'lead_id': source.id,
        })

        self.assertEqual(response.status_code, 200)
        ids = {row['id'] for row in response.json()['data']}
        self.assertEqual(ids, {visible_duplicate.id})
        self.assertNotIn(source.id, ids)
        self.assertNotIn(hidden_duplicate.id, ids)

    def test_batch_assignment_returns_per_row_success_and_failure(self):
        visible = self.create_lead()
        hidden = self.create_lead(
            company_name='不可分配线索',
            phone='13300133000',
            email='assign-hidden@example.com',
            owner=self.other_user,
            department=self.other_department,
        )

        response = self.post_json('customer:crm_lead_assign', {
            'ids': [visible.id, hidden.id, 999999],
            'owner_id': self.assignee.id,
            'department_id': self.department.id,
        })

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload['code'], 0)
        self.assertEqual(payload['summary'], {'success': 1, 'failed': 2})
        self.assertEqual([row['ok'] for row in payload['results']], [True, False, False])
        visible.refresh_from_db()
        self.assertEqual(visible.owner, self.assignee)
        self.assertEqual(visible.status, Lead.Status.ASSIGNED)

    def test_batch_invalidation_requires_reason_and_reports_each_row(self):
        first = self.create_lead()
        second = self.create_lead(
            company_name='南京待作废线索',
            phone='13200132000',
            email='invalid@example.com',
        )
        missing_reason = self.post_json('customer:crm_lead_invalidate', {
            'ids': [first.id],
            'reason': '',
        })

        self.assertEqual(missing_reason.status_code, 400)
        self.assertEqual(missing_reason.json()['code'], 400)

        response = self.post_json('customer:crm_lead_invalidate', {
            'ids': [first.id, second.id],
            'reason': '明确无采购计划',
        })

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['summary'], {'success': 2, 'failed': 0})
        first.refresh_from_db()
        second.refresh_from_db()
        self.assertEqual(first.status, Lead.Status.INVALID)
        self.assertEqual(second.invalid_reason, '明确无采购计划')

    def test_conversion_endpoint_creates_customer_contact_and_is_scoped(self):
        lead = self.create_lead(status=Lead.Status.QUALIFIED)

        response = self.client.post(reverse('customer:crm_lead_convert', args=[lead.id]))

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload['code'], 0)
        self.assertGreater(payload['data']['customer_id'], 0)
        self.assertGreater(payload['data']['contact_id'], 0)
        lead.refresh_from_db()
        self.assertEqual(lead.status, Lead.Status.CONVERTED)

    def test_malformed_json_uses_stable_error_shape(self):
        response = self.client.post(
            reverse('customer:crm_lead_assign'),
            data='{broken',
            content_type='application/json',
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json(), {
            'code': 400,
            'message': '请求数据不是有效的 JSON',
            'errors': {},
        })
