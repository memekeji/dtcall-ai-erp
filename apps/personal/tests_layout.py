from django.conf import settings
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.user.models import Admin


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
        response = self.client.get(reverse('personal:work_report_list'))
        content = response.content.decode()

        self.assertEqual(response.status_code, 200)
        self.assertNotIn('<div class="layui-card-header">', content)
        self.assertNotIn('<h3>工作汇报</h3>', content)
        self.assertIn('placeholder="搜索汇报标题"', content)
        self.assertIn('新增汇报', content)
        self.assertIn('<table class="layui-table">', content)

    def test_personal_dashboard_renders_without_removed_schedule_context(self):
        response = self.client.get(reverse('personal:dashboard'))

        self.assertEqual(response.status_code, 200)
