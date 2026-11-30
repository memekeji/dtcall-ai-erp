from io import StringIO

from captcha.models import CaptchaStore
from django.conf import settings
from django.contrib.auth.models import Group, Permission
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse
from django.core.management import call_command

from apps.department.models import Department
from apps.user.models import Admin, Menu, SystemModule
from apps.user.models.permission import DepartmentGroup
from apps.user.views.group_permission_view import GroupPermissionView


TEST_MIDDLEWARE = [
    middleware for middleware in settings.MIDDLEWARE
    if middleware not in {
        'apps.system.middleware.database_setup_middleware.DatabaseSetupMiddleware',
        'apps.system.middleware.deployment_license.DeploymentLicenseMiddleware',
    }
]


@override_settings(MIDDLEWARE=TEST_MIDDLEWARE)
class UserRoleAssignmentTests(TestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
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

    def test_personal_center_is_for_active_users_without_a_role(self):
        self.client.force_login(self.user)
        self.assertContains(self.client.get(reverse('user:employee_center')), '编辑个人信息')
        url = reverse('user:employee_center_update')
        self.assertContains(self.client.get(url), '保存')
        response = self.client.post(url, {
            'name': self.user.name, 'mobile': '13800138000', 'sex': '1',
            'home_address': '新的联系方式', 'did': 999, 'status': 0,
            'username': 'wrong', 'job_number': 'wrong', 'id': self.operator.id,
        })
        self.assertEqual(response.json()['code'], 0)
        self.user.refresh_from_db()
        self.assertEqual(self.user.home_address, '新的联系方式')
        self.assertEqual(self.user.did, self.department.id)
        self.assertEqual(self.user.username, 'role-assignment-user')
        self.assertEqual(self.user.status, 1)
        self.assertNotEqual(self.user.job_number, 'wrong')
        self.client.logout()
        self.assertEqual(self.client.get(url).status_code, 302)

    def test_configured_conversation_and_department_permissions_match_runtime(self):
        self.role.permissions.add(*Permission.objects.filter(
            content_type__app_label='user', codename__in=[
                'view_conversation_center', 'send_conversation_message', 'view_department',
            ],
        ))
        self.client.force_login(self.user)
        self.assertEqual(self.client.get('/message/conversations/page/').status_code, 403)
        self.assertEqual(self.client.get('/message/conversations/').status_code, 403)
        DepartmentGroup.objects.create(department=self.department, group=self.role)
        cache.clear()
        self.assertContains(self.client.get('/message/conversations/page/'), 'conversation-shell')
        self.assertEqual(self.client.get('/message/conversations/').status_code, 200)
        self.assertTrue(self.user.has_perm('message.send_conversation_message'))
        self.assertFalse(self.user.has_perm('message.start_direct_conversation'))
        self.assertEqual(self.client.get('/system/department/').status_code, 200)
        self.assertEqual(self.client.get(reverse('user:user_roles', args=[self.operator.pk])).status_code, 403)

    def test_role_permission_editor_loads_legacy_grants_and_can_revoke_them(self):
        native = Permission.objects.get(content_type__app_label='message', codename='view_conversation_center')
        configured = Permission.objects.get(content_type__app_label='user', codename='view_conversation_center')
        self.role.permissions.add(native)
        url = reverse('user:group_permission', args=[self.role.id])
        self.assertContains(self.client.get(url), '角色权限配置')
        response = self.client.get(url)
        self.assertIn(configured.id, response.context['group_permission_ids'])
        self.assertNotIn(native.id, response.context['group_permission_ids'])
        module, _ = SystemModule.objects.get_or_create(code='personal', defaults={'name': '个人办公'})
        menu = Menu.objects.create(title='在线沟通', src='/message/conversations/page/', module=module)
        menu_url = reverse('user:menu_permissions', args=[menu.pk])
        details = self.client.get(menu_url, {'group_id': self.role.pk})
        self.assertEqual(details.status_code, 200)
        self.assertTrue(details.json()['data']['view_permission']['checked'])
        self.assertEqual(self.client.get(reverse('user:menu_permissions', args=[99999999])).status_code, 404)
        self.assertEqual(self.client.post(url, {'permissions[]': [99999999]}).status_code, 400)
        self.assertTrue(self.role.permissions.filter(pk=native.id).exists())
        self.assertEqual(self.client.post(url).status_code, 200)
        self.assertFalse(self.role.permissions.exists())
        self.assertFalse(self.client.get(menu_url, {'group_id': self.role.pk}).json()['data']['view_permission']['checked'])

    def test_permission_summary_counts_unique_catalog_entries(self):
        view = GroupPermissionView()
        entries = view._get_all_defined_permission_nodes()
        self.assertTrue(entries)
        self.assertEqual(len(entries), len({entry['id'] for entry in entries}))

    def test_disabled_roles_are_immediately_revoked_and_cannot_be_reassigned(self):
        permission = Permission.objects.get(
            content_type__app_label='user', codename='view_conversation_center',
        )
        self.role.permissions.add(permission)
        self.user.groups.add(self.role)
        DepartmentGroup.objects.create(department=self.department, group=self.role)
        self.assertTrue(self.user.has_perm('message.view_conversation_center'))
        self.assertEqual(self.client.post(reverse('user:group_toggle_status', args=[self.role.pk])).status_code, 200)
        self.assertFalse(self.user.has_perm('message.view_conversation_center'))
        save_url = reverse('user:user_role_assignment')
        self.assertEqual(self.client.post(save_url, {'user_id': self.user.id}).status_code, 200)
        response = self.client.post(save_url, {
            'user_id': self.user.id, 'role_ids[]': [self.role.id],
        })
        self.assertEqual(response.status_code, 400)

    def test_permission_management_role_reinitializes_only_configured_permissions(self):
        self.role.permissions.add(Permission.objects.get(
            content_type__app_label='message', codename='view_conversation_center',
        ))
        call_command('init_permissions', verbosity=0, stdout=StringIO())
        self.assertEqual(set(self.role.permissions.values_list('id', flat=True)), {
            Permission.objects.get(content_type__app_label='message', codename='view_conversation_center').id,
        })
        admin_role = Group.objects.get(name='管理员')
        catalog_ids = {entry['id'] for entry in GroupPermissionView()._get_all_defined_permission_nodes()}
        self.assertTrue(catalog_ids <= set(admin_role.permissions.values_list('id', flat=True)))

    def test_department_view_permission_does_not_bypass_route_write_permission(self):
        self.role.permissions.add(Permission.objects.get(
            content_type__app_label='user', content_type__model='permission', codename='view_department',
        ))
        DepartmentGroup.objects.create(department=self.department, group=self.role)
        cache.clear()
        self.client.force_login(self.user)
        response = self.client.post(
            '/system/department/add/',
            {}, HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertEqual(response.status_code, 403)
        self.role.permissions.add(Permission.objects.get(
            content_type__app_label='user', content_type__model='permission', codename='add_department',
        ))
        cache.clear()
        response = self.client.post('/system/department/add/', {
            'name': '新增回归部门', 'code': 'ROLE002', 'status': 1, 'sort': 0,
        }, HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertEqual(response.json()['code'], 0, response.json())

    def test_login_inherits_without_copying_department_roles_and_deletion_revokes(self):
        self.role.permissions.add(self.permission)
        DepartmentGroup.objects.create(department=self.department, group=self.role)
        captcha = CaptchaStore.objects.create(challenge='rbtest', response='rbtest')
        self.client.logout()
        response = self.client.post(reverse('user:login-submit'), {
            'username': self.user.username, 'password': 'test-password',
            'captcha': captcha.response, 'captcha_key': captcha.hashkey,
        })
        self.assertEqual(response.json()['code'], 0, response.json())
        self.assertTrue(self.user.has_perm('user.view_role'))
        self.assertFalse(self.user.groups.exists())
        self.client.force_login(self.operator)
        self.assertEqual(self.client.delete(reverse('user:group_detail', args=[self.role.pk])).status_code, 200)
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

