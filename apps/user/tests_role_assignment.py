from io import StringIO
from datetime import date

from captcha.models import CaptchaStore
from django.conf import settings
from django.contrib.auth.models import Group, Permission
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse
from django.core.management import call_command

from apps.department.models import Department
from apps.personal.models import WorkRecord, WorkReport
from apps.user.models import Admin, EmployeeContract, Menu, SystemModule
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

    def test_department_admin_can_open_and_save_work_record_drawer(self):
        role = Group.objects.get(name='管理员')
        DepartmentGroup.objects.create(department=self.department, group=role)
        self.client.force_login(self.user)
        url = reverse('personal:work_record_add') + '?drawer=1'
        self.assertEqual(self.client.get(url).status_code, 200)
        response = self.client.post(url, {
            'title': '权限回归记录', 'content': '核对工作日历', 'work_type': 'daily',
            'work_date': '2026-12-04', 'start_time': '09:00', 'end_time': '10:00',
            'duration': '1', 'progress': '50', 'difficulty': '3',
        })
        self.assertTrue(response.context['saved_success'])
        record = WorkRecord.objects.get(user=self.user)
        self.assertEqual(record.department_id, self.department.pk)
        self.assertEqual(self.client.get(reverse('personal:dashboard')).status_code, 200)
        self.assertEqual(self.client.get(reverse('personal:work_record_edit', args=[record.pk])).status_code, 200)
        WorkRecord.objects.filter(pk=record.pk).update(user=self.operator)
        self.assertEqual(self.client.get(reverse('personal:work_record_edit', args=[record.pk])).status_code, 404)

    def test_personal_view_grants_do_not_expose_or_authorize_write_actions(self):
        self.role.permissions.add(*Permission.objects.filter(
            content_type__app_label='user', content_type__model='permission',
            codename__in=['view_work_calendar', 'view_report'],
        ))
        DepartmentGroup.objects.create(department=self.department, group=self.role)
        self.client.force_login(self.user)
        self.assertNotContains(self.client.get(reverse('personal:work_calendar')), '?drawer=1')
        self.assertNotContains(self.client.get(reverse('personal:work_report_list')), reverse('personal:work_report_add'))
        for route in ('personal:work_record_add', 'personal:work_report_add'):
            with self.subTest(route=route):
                self.assertEqual(self.client.get(reverse(route)).status_code, 403)
                self.assertEqual(self.client.post(reverse(route), {}).status_code, 403)
        self.assertFalse(WorkReport.objects.exists())

    def test_role_editor_and_runtime_use_the_same_permissions(self):
        cases = (
            ('/personal/workcalendar/', 'view_work_calendar', 'add_work_calendar', '/personal/record/add/'),
            ('/personal/note/', 'view_personal_note', 'add_personal_note', '/personal/note/add/'),
            ('/project/task/', 'view_task', 'add_task', '/adm/task/add/'),
            ('/task/workhour/', 'view_workhour', 'add_workhour', '/adm/task/workhour/add/'),
            ('/customer/spider_task/', 'view_spider_task', 'add_spider_task', '/spider/create/'),
        )
        DepartmentGroup.objects.create(department=self.department, group=self.role)
        for path, view_code, add_code, add_path in cases:
            with self.subTest(path=path):
                self.client.force_login(self.operator)
                menu = Menu.objects.get(src=path)
                data = self.client.get(reverse('user:menu_permissions', args=[menu.pk]),
                                       {'group_id': self.role.pk}).json()['data']
                self.assertEqual(data['view_permission']['codename'], view_code)
                actions = {p['codename']: p['id'] for page in data['permissions'].values()
                           for items in page.values() for p in items}
                self.assertIn(add_code, actions)
                grants = reverse('user:group_permission', args=[self.role.pk])
                self.assertEqual(self.client.post(grants, {'permissions[]': [data['view_permission']['id']]}).status_code, 200)
                self.client.force_login(self.user)
                self.assertEqual(self.client.get(path).status_code, 200)
                self.assertEqual(self.client.get(add_path).status_code, 403)
                self.client.force_login(self.operator)
                self.assertEqual(self.client.post(grants, {'permissions[]': [data['view_permission']['id'], actions[add_code]]}).status_code, 200)
                self.client.force_login(self.user)
                self.assertEqual(self.client.get(add_path).status_code, 200)

    def test_workhour_grant_does_not_allow_recording_hours_on_unrelated_tasks(self):
        from apps.project.models import Task, WorkHour

        DepartmentGroup.objects.create(department=self.department, group=Group.objects.get(name='管理员'))
        own = Task.objects.create(title='本人工时任务', creator=self.user)
        other = Task.objects.create(title='他人工时任务', creator=self.operator)
        self.client.force_login(self.user)
        url = '/adm/task/workhour/add/'
        self.assertNotContains(self.client.get(url), other.title)
        form = {'user_id': self.user.pk, 'work_date': '2026-12-04', 'hours': '1'}
        self.assertEqual(self.client.post(url, {**form, 'task_id': other.pk}).status_code, 403)
        self.assertTrue(self.client.post(url, {**form, 'task_id': own.pk}).json()['code'] == 0)
        self.assertEqual(list(WorkHour.objects.values_list('task_id', flat=True)), [own.pk])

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

    def test_recruitment_menu_uses_route_after_rename_and_separates_view_from_actions(self):
        menu = Menu.objects.get(src='/hrbp/screening/')
        menu.title = '自定义筛选入口'
        menu.save(update_fields=['title'])
        details = self.client.get(reverse('user:menu_permissions', args=[menu.pk]), {'group_id': self.role.pk}).json()['data']
        self.assertEqual(details['view_permission']['codename'], 'view_hrbp_screening')
        codes = {p['codename'] for group in details['permissions'].values() for items in group.values() for p in items}
        self.assertEqual(codes, {'manage_hrbp_screening'})
        self.role.permissions.add(details['view_permission']['id'])
        DepartmentGroup.objects.create(department=self.department, group=self.role)
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(menu.src).status_code, 200)
        self.assertEqual(self.client.post('/hrbp/screening/batch-approve/', HTTP_X_REQUESTED_WITH='XMLHttpRequest').status_code, 403)

    def test_model_configuration_permission_not_ai_task_permission(self):
        menu = Menu.objects.get(src='/ai/model-config/list/')
        details = self.client.get(reverse('user:menu_permissions', args=[menu.pk]), {'group_id': self.role.pk}).json()['data']
        self.assertEqual(details['view_permission']['codename'], 'view_model_config')
        self.role.permissions.add(details['view_permission']['id'])
        DepartmentGroup.objects.create(department=self.department, group=self.role)
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(menu.src).status_code, 200)

    def test_init_permissions_does_not_regrant_removed_admin_permissions(self):
        admin_role = Group.objects.get(name='管理员')
        admin_role.permissions.remove(self.permission)
        call_command('init_permissions', verbosity=0)
        self.assertFalse(admin_role.permissions.filter(pk=self.permission.pk).exists())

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

    def test_department_employee_role_opens_employee_page_and_list_api(self):
        self.role.permissions.add(Permission.objects.get(
            content_type__app_label='user', content_type__model='permission',
            codename='view_employee',
        ))
        DepartmentGroup.objects.create(department=self.department, group=self.role)
        cache.clear()
        self.client.force_login(self.user)

        page = self.client.get(reverse('user:employee_list'))
        listing = self.client.get(reverse('user:admin_list'), {
            'dept_id': self.department.pk,
        }, HTTP_X_REQUESTED_WITH='XMLHttpRequest')

        self.assertEqual(page.status_code, 200)
        self.assertEqual(listing.status_code, 200)
        self.assertEqual(listing.json()['code'], 0)

    def test_employee_list_and_record_access_are_limited_to_visible_departments(self):
        other_department = Department.objects.create(name='员工范围外部门', code='ROLE003')
        other_employee = Admin.objects.create_user(
            username='employee-outside-scope', password='test-password',
            name='范围外员工', did=other_department.pk, status=1,
        )
        self.role.permissions.add(*Permission.objects.filter(
            content_type__app_label='user', content_type__model='permission',
            codename__in=['view_employee', 'change_employee'],
        ))
        DepartmentGroup.objects.create(department=self.department, group=self.role)
        self.user.auth_dids = str(self.department.pk)
        self.user.son_dids = ''
        self.user.save(update_fields=['auth_dids', 'son_dids'])
        cache.clear()
        self.client.force_login(self.user)

        listing = self.client.get(reverse('user:admin_list'), HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        outside_filter = self.client.get(reverse('user:admin_list'), {
            'dept_id': other_department.pk,
        }, HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        detail = self.client.get(reverse('user:employee_detail', args=[other_employee.pk]))
        edit = self.client.get(reverse('user:employee_update', args=[other_employee.pk]))

        self.assertEqual(listing.status_code, 200)
        self.assertNotIn(other_employee.pk, {item['id'] for item in listing.json()['data']})
        self.assertEqual(outside_filter.status_code, 403)
        self.assertEqual(detail.status_code, 404)
        self.assertEqual(edit.status_code, 404)
        self.user.auth_dids = f'bad, {other_department.pk},'
        self.user.save(update_fields=['auth_dids'])
        self.assertEqual(self.client.get(reverse('user:employee_detail', args=[other_employee.pk])).status_code, 200)
        self.user.auth_dids = ''
        self.user.save(update_fields=['auth_dids'])
        self.role.permissions.add(Permission.objects.get(
            content_type__app_label='user', content_type__model='permission', codename='access_all_departments',
        ))
        cache.clear()
        self.assertEqual(self.client.get(reverse('user:employee_detail', args=[other_employee.pk])).status_code, 200)

    def test_employee_mutations_require_the_matching_permission(self):
        self.client.force_login(self.user)
        employee = Admin.objects.create_user(
            username='employee-mutation-target', password='test-password',
            name='修改目标', did=self.department.pk, status=1,
        )

        update = self.client.post(reverse('user:employee_update', args=[employee.pk]), {'name': '越权修改'})
        delete = self.client.post(reverse('user:employee_delete'), {'ids[]': [employee.pk]})
        reset_password = self.client.post(reverse('user:employee_reset_password', args=[employee.pk]), {'password': 'changed'})
        change_status = self.client.post(reverse('user:employee_change_status', args=[employee.pk]), {'status': 0})

        self.assertEqual(update.status_code, 403)
        self.assertEqual(delete.status_code, 403)
        self.assertEqual(reset_password.status_code, 403)
        self.assertEqual(change_status.status_code, 403)
        employee.refresh_from_db()
        self.assertEqual(employee.name, '修改目标')
        self.assertEqual(employee.status, 1)

    def test_employee_write_actions_are_visible_only_to_authorized_users(self):
        self.role.permissions.add(Permission.objects.get(
            content_type__app_label='user', content_type__model='permission',
            codename='view_employee',
        ))
        DepartmentGroup.objects.create(department=self.department, group=self.role)
        cache.clear()
        self.client.force_login(self.user)
        page = self.client.get(reverse('user:employee_list'))
        self.assertEqual(page.status_code, 200)
        body = page.content.decode()
        self.assertNotIn('id="addBtn"', body)
        self.assertNotIn("lay-event=\"edit\"", body)
        self.assertNotIn("lay-event=\"resetPwd\"", body)
        self.assertNotIn("lay-event=\"delete\"", body)

    def test_employee_create_checks_destination_and_writes_usable_password(self):
        other_department = Department.objects.create(name='员工表单范围外部门', code='ROLE006')
        self.role.permissions.add(*Permission.objects.filter(
            content_type__app_label='user', content_type__model='permission',
            codename__in=['view_employee', 'add_employee'],
        ))
        DepartmentGroup.objects.create(department=self.department, group=self.role)
        cache.clear()
        self.client.force_login(self.user)
        payload = {
            'username': 'created-outside-department', 'password': 'Valid-Employee-Password-2026!',
            'name': '越界新员工', 'email': '', 'mobile': '13800138000', 'sex': '1',
            'did': str(other_department.pk), 'type': '正式员工', 'job_number': 'OUT001',
            'status': '1', 'entry_time': '2026-11-30', 'position_id': '0', 'pid': '0',
            'secondary_departments': [other_department.pk], 'sip_account': '',
            'sip_password': '', 'desc': '',
        }
        url = reverse('user:employee_create')
        response = self.client.post(url, payload)
        self.assertIn('did', response.json()['form_errors'])
        self.assertFalse(Admin.objects.filter(username='created-outside-department').exists())
        payload['did'] = self.department.pk
        response = self.client.post(url, payload)
        self.assertEqual(response.json()['code'], 0, response.json())
        employee = Admin.objects.get(pk=response.json()['data']['id'])
        self.assertFalse(employee.secondary_departments.exists())
        from apps.user.auth_backend import AdminAuthBackend
        self.assertEqual(AdminAuthBackend().authenticate(None, employee.username, payload['password']), employee)

    def test_disabled_department_and_main_department_change_invalidate_role_cache(self):
        self.role.permissions.add(self.permission)
        DepartmentGroup.objects.create(department=self.department, group=self.role)
        self.assertTrue(self.user.has_perm('user.view_role'))

        response = self.client.post(reverse('department_change_status', args=[self.department.pk]), {'status': 0})

        self.assertEqual(response.status_code, 200)
        self.assertFalse(self.user.has_perm('user.view_role'))
        self.client.post(reverse('department_change_status', args=[self.department.pk]), {'status': 1})
        self.assertTrue(self.user.has_perm('user.view_role'))
        other_department = Department.objects.create(name='权限调岗目标', code='ROLE004')
        self.user.did = other_department.pk
        self.user.save(update_fields=['did'])
        self.assertFalse(self.user.has_perm('user.view_role'))

    def test_department_role_management_cannot_change_outside_visible_department(self):
        self.role.permissions.add(Permission.objects.get(
            content_type__app_label='user', content_type__model='permission',
            codename='manage_department_role',
        ))
        self.user.auth_dids = str(self.department.pk)
        self.user.save(update_fields=['auth_dids'])
        other_department = Department.objects.create(name='角色管理范围外', code='ROLE005')
        DepartmentGroup.objects.create(department=self.department, group=self.role)
        cache.clear()
        self.client.force_login(self.user)

        inside = self.client.get(reverse('user:department_role_management', args=[self.department.pk]))
        outside = self.client.get(reverse('user:department_role_management', args=[other_department.pk]))
        outside_save = self.client.post(reverse('user:department_role_management', args=[other_department.pk]), {})

        self.assertEqual(inside.status_code, 200)
        self.assertEqual(outside.status_code, 404)
        self.assertEqual(outside_save.status_code, 404)

    def test_department_staff_cannot_manage_more_privileged_accounts(self):
        self.operator.did = self.department.pk
        self.operator.save(update_fields=['did'])
        self.role.permissions.add(*Permission.objects.filter(
            content_type__app_label='user', content_type__model='permission',
            codename__in=['change_employee', 'delete_employee', 'change_role'],
        ))
        DepartmentGroup.objects.create(department=self.department, group=self.role)
        cache.clear()
        self.client.force_login(self.user)
        self.assertEqual(self.client.post(reverse('user:employee_reset_password', args=[self.operator.pk]), {
            'password': 'test-password',
        }).status_code, 403)
        self.assertEqual(self.client.post(reverse('user:employee_change_status', args=[self.operator.pk]), {
            'status': '0',
        }).status_code, 403)
        self.assertEqual(self.client.post(reverse('user:admin_delete'), {'ids[]': [self.operator.pk]}).status_code, 403)
        self.assertEqual(self.client.post(reverse('user:user_role_assignment'), {'user_id': self.operator.pk}).status_code, 403)

    def test_department_reactivation_requires_authority_over_its_roles(self):
        self.department.status = 0
        self.department.save()
        self.role.permissions.add(self.permission)
        DepartmentGroup.objects.create(department=self.department, group=self.role)
        self.user.user_permissions.add(Permission.objects.get(
            content_type__app_label='user', content_type__model='permission', codename='toggle_department_status',
        ))
        cache.clear()
        self.client.force_login(self.user)
        url = reverse('department_change_status', args=[self.department.pk])
        self.assertEqual(self.client.post(url, {'status': 1}).status_code, 403)
        self.department.refresh_from_db()
        self.assertEqual(self.department.status, 0)
        self.user.user_permissions.add(self.permission)
        cache.clear()
        self.assertEqual(self.client.post(url, {'status': 1}).json()['code'], 0)

    def test_department_tree_and_employee_selector_hide_other_departments(self):
        outside = Department.objects.create(name='组织架构范围外')
        self.department.pid = outside.pk
        self.department.save()
        self.user.user_permissions.add(Permission.objects.get(
            content_type__app_label='user', content_type__model='permission', codename='view_department',
        ))
        cache.clear()
        self.client.force_login(self.user)
        self.assertEqual([d['id'] for d in self.client.get(reverse('department_tree_api')).json()['data']], [self.department.pk])
        self.assertEqual([d['id'] for d in self.client.get(reverse('department_list_api')).json()['data']], [self.department.pk])
        self.assertEqual(self.client.get(reverse('department_detail', args=[outside.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse('department_employees_api', args=[outside.pk])).status_code, 404)

    def test_direct_permission_changes_clear_warm_permissions(self):
        self.assertFalse(self.user.has_perm('user.view_role'))
        self.permission.admin_set.add(self.user)
        self.assertTrue(self.user.has_perm('user.view_role'))
        self.permission.admin_set.clear()
        self.assertFalse(self.user.has_perm('user.view_role'))

    def test_employee_contract_permission_and_scope_apply_to_detail_and_delete(self):
        contract = EmployeeContract.objects.create(
            employee=self.user, department=self.department, contract_number='SCOPE-CONTRACT',
            contract_type='fixed', start_date=date(2026, 1, 1), end_date=date(2026, 12, 31),
            salary=10000, position='复测岗位',
        )
        other = Department.objects.create(name='合同管理范围外')
        viewer = Admin.objects.create_user(username='contract-scope-viewer', did=other.pk)
        viewer.user_permissions.add(*Permission.objects.filter(
            content_type__app_label='user', content_type__model='permission',
            codename__in=['view_employee', 'view_employee_contract', 'delete_employee_contract'],
        ))
        self.client.force_login(viewer)
        self.assertEqual(self.client.get(reverse('user:employee_contract_detail', args=[contract.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse('user:employee_contract_delete', args=[contract.pk])).status_code, 404)
        viewer.user_permissions.add(Permission.objects.get(
            content_type__app_label='user', content_type__model='permission', codename='access_all_departments',
        ))
        response = self.client.get(reverse('user:employee_contract_detail', args=[contract.pk]))
        self.assertContains(response, contract.contract_number)
        self.assertEqual(list(self.client.get(reverse('user:employee_detail', args=[self.user.pk])).context['contracts']), [contract])
        viewer.user_permissions.remove(Permission.objects.get(
            content_type__app_label='user', content_type__model='permission', codename='view_employee_contract',
        ))
        response = self.client.get(reverse('user:employee_detail', args=[self.user.pk]))
        self.assertEqual(list(response.context['contracts']), [])
        self.client.force_login(self.operator)
        self.assertEqual(self.client.post(reverse('user:employee_delete'), {'ids[]': [self.user.pk]}).status_code, 409)
        self.assertTrue(EmployeeContract.objects.filter(pk=contract.pk).exists())

