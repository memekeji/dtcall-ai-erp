from django.conf import settings
from django.contrib.auth.models import Group, Permission
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.department.models import Department
from apps.user.models import Admin
from apps.user.models.permission import DepartmentGroup


TEST_MIDDLEWARE = [
    middleware for middleware in settings.MIDDLEWARE
    if middleware not in {
        'apps.system.middleware.permission_middleware.PermissionMiddleware',
        'apps.system.middleware.database_setup_middleware.DatabaseSetupMiddleware',
    }
]


@override_settings(MIDDLEWARE=TEST_MIDDLEWARE)
class UserRoleAssignmentTests(TestCase):
    def setUp(self):
        self.department = Department.objects.create(name='角色测试部门', code='ROLE001')
        self.user = Admin.objects.create_user(
            username='role-assignment-user', password='test-password',
            name='测试员工', did=self.department.id, status=1,
        )
        self.operator = Admin.objects.create_user(
            username='role-assignment-admin', password='test-password',
            is_superuser=True, is_staff=True, status=1,
        )
        self.client.force_login(self.operator)
        self.role = Group.objects.create(name='测试角色')
        self.permission = Permission.objects.get(
            content_type__app_label='user', codename='view_role',
        )

    def test_individual_role_api_reads_and_replaces_direct_roles(self):
        get_url = reverse('user:user_roles', kwargs={'user_id': self.user.id})
        save_url = reverse('user:user_role_assignment')

        response = self.client.get(get_url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['data'], [])
        self.assertFalse(self.user.has_perm('user.view_role'))

        self.role.permissions.add(self.permission)

        response = self.client.post(save_url, {
            'user_id': self.user.id,
            'role_ids[]': [self.role.id],
        })

        self.assertEqual(response.status_code, 200)
        self.assertEqual(list(self.user.groups.values_list('id', flat=True)), [self.role.id])
        self.assertTrue(self.user.has_perm('user.view_role'))

        self.client.post(save_url, {'user_id': self.user.id, 'role_ids[]': []})
        self.assertFalse(self.user.has_perm('user.view_role'))

    def test_department_role_changes_immediately_update_member_permissions(self):
        self.role.permissions.add(self.permission)
        self.assertFalse(self.user.has_perm('user.view_role'))

        response = self.client.post(
            reverse('user:department_role_management', kwargs={
                'department_id': self.department.id,
            }),
            {'department_role_ids[]': [self.role.id]},
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(self.user.has_perm('user.view_role'))
        page = self.client.get(reverse('user:department_role_management', kwargs={
            'department_id': self.department.id,
        }))
        self.assertContains(page, '测试角色（部门）')

        self.client.post(
            reverse('user:department_role_management', kwargs={
                'department_id': self.department.id,
            }),
            {'department_role_ids[]': []},
        )
        self.assertFalse(self.user.has_perm('user.view_role'))

