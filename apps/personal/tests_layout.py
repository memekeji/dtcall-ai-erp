from django.conf import settings
from django.contrib.auth.models import Permission
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.user.models import Admin
from apps.personal.models import PersonalContact
from apps.system.models import Notice


TEST_MIDDLEWARE = [
    middleware
    for middleware in settings.MIDDLEWARE
    if middleware
    not in {
        'apps.system.middleware.permission_middleware.PermissionMiddleware',
        'apps.system.middleware.database_setup_middleware.DatabaseSetupMiddleware',
    }
]


@override_settings(MIDDLEWARE=TEST_MIDDLEWARE)
class PersonalReportListLayoutTests(TestCase):
    def setUp(self):
        self.user = Admin.objects.create_user(
            username='personal-report-layout-user',
            email='personal-report-layout@example.com',
            password='password123',
            name='工作汇报布局测试员',
        )
        self.client.force_login(self.user)

    def test_report_list_omits_redundant_content_heading(self):
        self.user.user_permissions.add(Permission.objects.get(
            content_type__app_label='user', content_type__model='permission', codename='add_report',
        ))
        response = self.client.get(reverse('personal:work_report_list'))
        content = response.content.decode()

        self.assertEqual(response.status_code, 200)
        self.assertNotIn('<div class="layui-card-header">', content)
        self.assertNotIn('<h3>工作汇报</h3>', content)
        self.assertIn('placeholder="搜索汇报标题"', content)
        self.assertIn('新增汇报', content)
        self.assertIn('<table class="layui-table">', content)

    def test_contact_detail_is_owner_scoped_and_shows_saved_fields(self):
        contact = PersonalContact.objects.create(
            user=self.user,
            name='详情联系人',
            company='示例公司',
            mobile='13800138000',
            address='示例地址',
            notes='联系备注',
        )
        response = self.client.get(reverse('personal:contact_detail', args=[contact.pk]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '示例公司')
        self.assertContains(response, '13800138000')
        self.assertContains(response, '示例地址')
        self.assertContains(response, '联系备注')

    def test_contact_detail_does_not_expose_another_users_record(self):
        another_user = Admin.objects.create_user(
            username='personal-contact-other-user', password='password123', name='其他员工')
        contact = PersonalContact.objects.create(user=another_user, name='私有联系人')

        response = self.client.get(reverse('personal:contact_detail', args=[contact.pk]))

        self.assertEqual(response.status_code, 404)

    def test_personal_dashboard_renders_without_removed_schedule_context(self):
        response = self.client.get(reverse('personal:dashboard'))

        self.assertEqual(response.status_code, 200)

    def test_published_notice_and_news_details_are_owner_independent_read_only_apis(self):
        notice = Notice.objects.create(
            title='个人公告详情', content='公告正文', notice_type='system',
            is_published=True, author=self.user,
        )
        news = Notice.objects.create(
            title='个人新闻详情', content='新闻正文', notice_type='company',
            is_published=True, author=self.user,
        )

        response = self.client.get(reverse('personal:notice_detail', args=[notice.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['data']['content'], '公告正文')

        response = self.client.get(reverse('personal:news_detail', args=[news.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['data']['content'], '新闻正文')

        response = self.client.get(reverse('personal:news_detail', args=[notice.pk]))
        self.assertEqual(response.status_code, 404)
