from django.conf import settings
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.department.models import Department
from apps.user.models import Admin
from apps.user.models.position import Position


TEST_MIDDLEWARE = [
    middleware for middleware in settings.MIDDLEWARE
    if middleware not in {
        'apps.system.middleware.permission_middleware.PermissionMiddleware',
        'apps.system.middleware.database_setup_middleware.DatabaseSetupMiddleware',
    }
]


@override_settings(MIDDLEWARE=TEST_MIDDLEWARE)
class PositionFormTests(TestCase):
    def setUp(self):
        self.user = Admin.objects.create_user(
            username='position-form-user',
            password='password123',
            name='岗位表单测试员',
        )
        self.client.force_login(self.user)
        self.active_department = Department.objects.create(
            name='客户服务部',
            status=1,
        )
        self.inactive_department = Department.objects.create(
            name='停用部门',
            status=0,
        )

    def test_position_form_exposes_active_departments_for_selection(self):
        response = self.client.get(reverse('position_add'))
        content = response.content.decode()

        self.assertEqual(response.status_code, 200)
        self.assertIn('const departmentOptions =', content)
        self.assertIn('const departmentListUrl = "/system/department/department-list-api/"', content)
        self.assertIn('class="department-picker"', content)
        self.assertIn('loadDepartments();', content)
        self.assertIn('搜索并选择部门', content)
        self.assertNotIn('class="department-selector"', content)
        self.assertIn('if (!isEditMode.value || !formData.position_id) return;', content)
        self.assertIn('const url = isEditMode.value', content)
        self.assertIn('padding: 0 12px 12px;', content)
        self.assertEqual(
            response.context['department_options'],
            [{'id': self.active_department.id, 'name': '客户服务部'}],
        )
        self.assertNotIn('placeholder="请输入部门ID"', content)

    def test_position_create_rejects_inactive_department(self):
        response = self.client.post(
            reverse('position_add'),
            {
                'title': '客户经理',
                'did': self.inactive_department.id,
                'sort': 0,
                'status': 1,
                'desc': '',
            },
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )

        payload = response.json()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(payload['code'], 1)
        self.assertIn('所选部门不存在或已停用', payload['msg'])
        self.assertFalse(Position.objects.filter(title='客户经理').exists())

    def test_position_create_accepts_active_department(self):
        response = self.client.post(
            reverse('position_add'),
            {
                'title': '客户经理',
                'did': self.active_department.id,
                'sort': 0,
                'status': 1,
                'desc': '负责客户服务',
            },
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )

        payload = response.json()
        position = Position.objects.get(title='客户经理')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(payload['code'], 0)
        self.assertEqual(position.did, self.active_department.id)
