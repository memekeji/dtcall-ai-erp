from io import StringIO
from datetime import datetime, timezone
from importlib import import_module
from pathlib import Path

from django.core.management import call_command
from django.apps import apps
from django.contrib.auth.models import Permission
from django.db import connection
from django.conf import settings
from django.test import SimpleTestCase, TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from apps.department.models import Department
from apps.user.forms import EmployeeForm
from apps.user.models import Admin, EmployeeContract
from apps.user.views.employee_views import normalize_employee_entry_time
from apps.user.models.position import Position
from apps.user.models.department import Department as UserDepartment
from apps.user.utils.date_utils import (
    date_to_timestamp, format_legacy_date, format_legacy_datetime,
    normalize_legacy_timestamp,
)


TEST_MIDDLEWARE = [
    middleware for middleware in settings.MIDDLEWARE
    if middleware not in {
        'apps.system.middleware.permission_middleware.PermissionMiddleware',
        'apps.system.middleware.database_setup_middleware.DatabaseSetupMiddleware',
    }
]


class PermissionInitializationPerformanceTests(TestCase):
    def test_idempotent_permission_initialization_uses_bounded_queries(self):
        with CaptureQueriesContext(connection) as queries:
            call_command('init_permissions', verbosity=0, stdout=StringIO())

        self.assertLessEqual(len(queries), 20)


class LegacyEmployeeDateUtilsTests(SimpleTestCase):
    def test_formats_compact_dates_and_timestamps_in_project_timezone(self):
        timestamp = int(datetime(
            2026, 8, 9, 16, 0, tzinfo=timezone.utc).timestamp())

        self.assertEqual(format_legacy_date(20260810), '2026-08-10')
        self.assertEqual(format_legacy_date(timestamp), '2026-08-10')
        self.assertEqual(format_legacy_date(timestamp * 1000), '2026-08-10')
        self.assertEqual(format_legacy_date(0), '')

        self.assertEqual(format_legacy_datetime(timestamp), '2026-08-10 00:00:00')
        self.assertEqual(
            format_legacy_datetime(timestamp * 1000), '2026-08-10 00:00:00'
        )
        self.assertEqual(format_legacy_datetime(20260810), '')
        self.assertEqual(format_legacy_datetime(0), '')

    def test_normalizes_compact_dates_and_milliseconds_to_timestamp_seconds(self):
        expected_timestamp = date_to_timestamp(datetime(2026, 8, 10).date())

        self.assertEqual(normalize_legacy_timestamp(20260810), expected_timestamp)
        self.assertEqual(normalize_legacy_timestamp(expected_timestamp * 1000), expected_timestamp)

    def test_normalizes_browser_date_before_form_binding(self):
        self.assertEqual(
            normalize_employee_entry_time({'entry_time': '2026-08-12'})['entry_time'],
            str(date_to_timestamp(datetime(2026, 8, 12).date())),
        )
        self.assertEqual(
            normalize_employee_entry_time({'entry_time': '20260812'})['entry_time'],
            '20260812',
        )

    def test_stores_date_only_values_as_local_midnight_unix_timestamps(self):
        stored_timestamp = date_to_timestamp(datetime(2026, 8, 10).date())

        self.assertEqual(format_legacy_date(stored_timestamp), '2026-08-10')
        self.assertEqual(len(str(stored_timestamp)), 10)


@override_settings(MIDDLEWARE=TEST_MIDDLEWARE)
class EmployeeEntryDateFormTests(TestCase):
    def setUp(self):
        self.department = Department.objects.create(
            name='测试部门',
            code='TEST001',
            status=1,
        )
        self.position = Position.objects.create(
            title='测试岗位',
            status=1,
        )

    def test_accepts_browser_date_input_and_saves_unix_timestamp(self):
        form = EmployeeForm(data={
            'username': 'employee-date-test',
            'password': 'secure-password',
            'name': '日期测试员工',
            'email': '',
            'mobile': '13800138000',
            'sex': '1',
            'did': str(self.department.id),
            'position_name': '',
            'type': '正式员工',
            'job_number': 'DATE001',
            'status': '1',
            'entry_time': '2026-08-10',
            'position_id': str(self.position.id),
            'pid': '0',
            'sip_account': '',
            'sip_password': '',
            'desc': '',
        })

        self.assertTrue(form.is_valid(), form.errors)
        employee = form.save()
        self.assertEqual(
            employee.entry_time,
            date_to_timestamp(datetime(2026, 8, 10).date()),
        )

        edit_form = EmployeeForm(instance=employee)
        self.assertEqual(edit_form['entry_time'].value().isoformat(), '2026-08-10')

        employee.is_superuser = True
        employee.save(update_fields=['is_superuser'])
        self.client.force_login(employee)
        response = self.client.get(reverse('user:admin_list'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['data'][0]['entry_time'], '2026-08-10')

    def test_list_and_detail_render_legacy_employee_dates_and_relations(self):
        manager = EmployeeForm(data={
            'username': 'employee-detail-manager',
            'password': 'secure-password',
            'name': '详情测试主管',
            'email': '',
            'mobile': '13600138000',
            'sex': '1',
            'did': str(self.department.id),
            'type': '正式员工',
            'job_number': 'DETAILMGR001',
            'status': '1',
            'entry_time': '2026-08-01',
            'position_id': str(self.position.id),
            'pid': '0',
            'sip_account': '',
            'sip_password': '',
            'desc': '',
        })
        self.assertTrue(manager.is_valid(), manager.errors)
        manager = manager.save()

        employee = EmployeeForm(data={
            'username': 'employee-detail-test',
            'password': 'secure-password',
            'name': '详情测试员工',
            'email': '',
            'mobile': '13800138001',
            'sex': '1',
            'did': str(self.department.id),
            'type': '正式员工',
            'job_number': 'DETAIL001',
            'status': '1',
            'entry_time': '2026-08-12',
            'position_id': str(self.position.id),
            'pid': str(manager.id),
            'sip_account': '',
            'sip_password': '',
            'desc': '',
        })
        self.assertTrue(employee.is_valid(), employee.errors)
        employee = employee.save()
        employee.last_login_time = int(datetime(
            2026, 8, 12, 8, 30, tzinfo=timezone.utc).timestamp())
        employee.save(update_fields=['last_login_time'])

        secondary_department = UserDepartment.objects.create(
            title='详情测试次部门',
            status=1,
        )
        employee.secondary_departments.add(secondary_department)
        employee.is_superuser = True
        employee.save(update_fields=['is_superuser'])
        self.client.force_login(employee)

        list_response = self.client.get(reverse('user:admin_list'))
        self.assertEqual(list_response.status_code, 200)
        list_item = next(
            item for item in list_response.json()['data']
            if item['id'] == employee.id
        )
        self.assertEqual(list_item['entry_time'], '2026-08-12')
        self.assertNotIn('1970-', list_item['entry_time'])

        detail_response = self.client.get(
            reverse('user:employee_detail', args=[employee.id])
        )
        self.assertEqual(detail_response.status_code, 200)
        self.assertContains(detail_response, '2026-08-12')
        self.assertContains(detail_response, '2026-08-12 16:30:00')
        self.assertContains(detail_response, self.department.name)
        self.assertContains(detail_response, secondary_department.title)
        self.assertContains(detail_response, manager.name)

    def test_timestamp_migration_converts_compact_employee_dates(self):
        employee = EmployeeForm(data={
            'username': 'employee-migration-test',
            'password': 'secure-password',
            'name': '迁移测试员工',
            'email': '',
            'mobile': '13800138002',
            'sex': '1',
            'did': str(self.department.id),
            'type': '正式员工',
            'job_number': 'MIGRATE001',
            'status': '1',
            'entry_time': '2026-08-12',
            'position_id': str(self.position.id),
            'pid': '0',
            'sip_account': '',
            'sip_password': '',
            'desc': '',
        })
        self.assertTrue(employee.is_valid(), employee.errors)
        employee = employee.save()

        Admin = type(employee)
        Admin.objects.filter(pk=employee.pk).update(
            entry_time=20260812,
            birthday=19900102,
            create_time=1723392000000,
            update_time=1723392000000,
            last_login_time=1723392000000,
        )
        migration = import_module(
            'apps.user.migrations.0004_normalize_admin_legacy_timestamps'
        )
        migration.normalize_admin_timestamps(apps, None)

        employee.refresh_from_db()
        expected_timestamp = date_to_timestamp(datetime(2026, 8, 12).date())
        self.assertEqual(employee.entry_time, expected_timestamp)
        self.assertEqual(
            employee.birthday,
            date_to_timestamp(datetime(1990, 1, 2).date()),
        )
        self.assertEqual(employee.last_login_time, 1723392000)
        self.assertEqual(employee.create_time, 1723392000)
        self.assertEqual(employee.update_time, 1723392000)

    def test_edit_keeps_browser_date_value_valid(self):
        employee = EmployeeForm(data={
            'username': 'employee-edit-date-test',
            'password': 'secure-password',
            'name': '编辑日期员工',
            'email': '',
            'mobile': '13900139000',
            'sex': '1',
            'did': str(self.department.id),
            'type': '正式员工',
            'job_number': 'EDITDATE001',
            'status': '1',
            'entry_time': '2018-05-03',
            'position_id': str(self.position.id),
            'pid': '0',
            'sip_account': '1001',
            'sip_password': '',
            'desc': '',
        })
        self.assertTrue(employee.is_valid(), employee.errors)
        employee = employee.save()

        form = EmployeeForm(
            data={
                'username': employee.username,
                'password': '',
                'name': '编辑后员工',
                'email': 'employee@example.com',
                'mobile': employee.mobile,
                'sex': '1',
                'did': str(self.department.id),
                'type': '正式员工',
                'job_number': employee.job_number,
                'status': '1',
                'entry_time': '2018-05-03',
                'position_id': str(self.position.id),
                'pid': '0',
                'sip_account': '1001',
                'sip_password': '',
                'desc': '日期不应导致编辑失败',
            },
            instance=employee,
        )

        self.assertTrue(form.is_valid(), form.errors)
        updated = form.save()
        self.assertEqual(
            updated.entry_time,
            date_to_timestamp(datetime(2018, 5, 3).date()),
        )
        self.assertEqual(updated.name, '编辑后员工')

    def test_edit_accepts_compatible_display_values_from_reused_panel(self):
        manager_form = EmployeeForm(data={
            'username': 'employee-manager',
            'password': 'secure-password',
            'name': '测试主管',
            'email': '',
            'mobile': '13600136000',
            'sex': '1',
            'did': str(self.department.id),
            'type': '正式员工',
            'job_number': 'MANAGER001',
            'status': '1',
            'entry_time': '2018-05-03',
            'position_id': str(self.position.id),
            'pid': '0',
            'sip_account': '',
            'sip_password': '',
            'desc': '',
        })
        self.assertTrue(manager_form.is_valid(), manager_form.errors)
        manager = manager_form.save()

        employee_form = EmployeeForm(data={
            'username': 'employee-display-values',
            'password': 'secure-password',
            'name': '显示值编辑员工',
            'email': '',
            'mobile': '13500135000',
            'sex': '男',
            'did': self.department.name,
            'type': '正式员工',
            'job_number': 'DISPLAY001',
            'status': '正常',
            'entry_time': '2018-05-03',
            'position_id': self.position.title,
            'pid': manager.name,
            'sip_account': '',
            'sip_password': '',
            'desc': '',
        })

        self.assertTrue(employee_form.is_valid(), employee_form.errors)
        employee = employee_form.save()
        self.assertEqual(employee.sex, 1)
        self.assertEqual(employee.did, self.department.id)
        self.assertEqual(employee.position_id, self.position.id)
        self.assertEqual(employee.pid, manager.id)
        self.assertEqual(employee.status, 1)

    def test_update_endpoint_accepts_existing_browser_date(self):
        employee_form = EmployeeForm(data={
            'username': 'employee-update-endpoint',
            'password': 'secure-password',
            'name': '接口编辑员工',
            'email': '',
            'mobile': '13700137000',
            'sex': '1',
            'did': str(self.department.id),
            'type': '正式员工',
            'job_number': 'ENDPOINT001',
            'status': '1',
            'entry_time': '2018-05-03',
            'position_id': str(self.position.id),
            'pid': '0',
            'sip_account': '1001',
            'sip_password': '',
            'desc': '',
        })
        self.assertTrue(employee_form.is_valid(), employee_form.errors)
        employee = employee_form.save()
        employee.user_permissions.add(Permission.objects.get(
            content_type__app_label='user', content_type__model='permission', codename='change_employee',
        ))
        self.client.force_login(employee)

        response = self.client.post(
            reverse('user:employee_update', args=[employee.id]),
            {
                'username': employee.username,
                'password': '',
                'name': '接口编辑后员工',
                'email': 'employee@example.com',
                'mobile': employee.mobile,
                'sex': '1',
                'did': str(self.department.id),
                'secondary_departments': [],
                'type': '正式员工',
                'job_number': employee.job_number,
                'status': '1',
                'entry_time': '2018-05-03',
                'position_id': str(self.position.id),
                'pid': '0',
                'sip_account': '1001',
                'sip_password': '',
                'desc': '接口提交成功',
            },
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['code'], 0)
        employee.refresh_from_db()
        self.assertEqual(
            employee.entry_time,
            date_to_timestamp(datetime(2018, 5, 3).date()),
        )
        self.assertEqual(employee.name, '接口编辑后员工')

    def test_update_endpoint_accepts_display_values_from_employee_panel(self):
        employee_form = EmployeeForm(data={
            'username': 'employee-display-endpoint',
            'password': 'secure-password',
            'name': '面板编辑员工',
            'email': '',
            'mobile': '13600136001',
            'sex': '1',
            'did': str(self.department.id),
            'type': '正式员工',
            'job_number': 'PANEL001',
            'status': '1',
            'entry_time': '2018-05-03',
            'position_id': str(self.position.id),
            'pid': '0',
            'sip_account': '',
            'sip_password': '',
            'desc': '',
        })
        self.assertTrue(employee_form.is_valid(), employee_form.errors)
        employee = employee_form.save()
        employee.user_permissions.add(Permission.objects.get(
            content_type__app_label='user', content_type__model='permission', codename='change_employee',
        ))
        self.client.force_login(employee)

        response = self.client.post(
            reverse('user:employee_update', args=[employee.id]),
            {
                'username': employee.username,
                'password': '',
                'name': '面板编辑成功',
                'email': 'employee@example.com',
                'mobile': employee.mobile,
                'sex': '男',
                'did': self.department.name,
                'secondary_departments': [],
                'type': '正式员工',
                'job_number': employee.job_number,
                'status': '正常',
                'entry_time': '2018-05-03',
                'position_id': self.position.title,
                'pid': '请选择上级主管',
                'sip_account': '1001',
                'sip_password': '',
                'desc': '兼容弹窗显示值',
            },
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['code'], 0)
        employee.refresh_from_db()
        self.assertEqual(employee.name, '面板编辑成功')
        self.assertEqual(employee.sex, 1)
        self.assertEqual(employee.did, self.department.id)
        self.assertEqual(employee.position_id, self.position.id)
        self.assertEqual(employee.pid, 0)
        self.assertEqual(employee.status, 1)


class EmployeePanelTemplateTests(SimpleTestCase):
    def test_employee_panel_loads_server_rendered_form_without_replacing_it(self):
        template = (Path(__file__).resolve().parents[2] / 'templates' / 'user' / 'list.html').read_text(encoding='utf-8')

        self.assertIn('function loadEmployeeForm(url, title)', template)
        self.assertIn("$('#slidePanelContent').load(url", template)
        self.assertNotIn('.employee-form-container', template)

    def test_employee_form_normalizes_browser_date_before_submit(self):
        template = (Path(__file__).resolve().parents[2] / 'templates' / 'user' / 'form.html').read_text(encoding='utf-8')

        self.assertIn("formData.set(\n                    'entry_time'", template)
        self.assertIn("entryTimeMatch[1] + entryTimeMatch[2].padStart(2, '0')", template)


@override_settings(MIDDLEWARE=TEST_MIDDLEWARE)
class EmployeeContractAndCenterFormTests(TestCase):
    def setUp(self):
        self.department = Department.objects.create(
            name='合同测试部门', code='CONTRACT001', status=1,
        )
        self.position = Position.objects.create(title='合同测试岗位', status=1)
        self.employee = Admin.objects.create_user(
            username='contract-center-test', password='test-password',
            name='合同测试员工', mobile='13800138000', email='', status=1, did=self.department.pk,
        )
        self.client.force_login(self.employee)

    def test_contract_create_renders_contract_fields_and_saves_contract(self):
        self.employee.user_permissions.add(Permission.objects.get(
            content_type__app_label='user', content_type__model='permission', codename='add_employee_contract',
        ))
        response = self.client.get(reverse('user:employee_contract_add'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'name="contract_number"')
        self.assertContains(response, 'name="employee"')
        self.assertNotContains(response, 'name="username"')

        response = self.client.post(reverse('user:employee_contract_add'), {
            'employee': self.employee.pk,
            'contract_type': 'fixed',
            'contract_number': 'CT-TEST-001',
            'start_date': '2026-01-01',
            'end_date': '2026-12-31',
            'salary': '12000.00',
            'position': '测试岗位',
            'department': self.department.pk,
            'remarks': '合同表单保存测试',
        }, HTTP_X_REQUESTED_WITH='XMLHttpRequest')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['code'], 0)
        self.assertTrue(EmployeeContract.objects.filter(
            contract_number='CT-TEST-001', remarks='合同表单保存测试',
        ).exists())

    def test_employee_form_exposes_personal_center_contact_fields(self):
        form = EmployeeForm(instance=self.employee)

        for field_name in ('home_address', 'current_address', 'contact', 'contact_mobile'):
            with self.subTest(field=field_name):
                self.assertIn(field_name, form.fields)

        response = self.client.post(reverse('user:employee_center_update'), {
            'username': self.employee.username,
            'password': '',
            'name': self.employee.name,
            'email': '',
            'mobile': self.employee.mobile,
            'sex': '1',
            'did': str(self.department.pk),
            'position_name': '',
            'type': '正式员工',
            'job_number': '',
            'status': '1',
            'entry_time': '2026-11-06',
            'position_id': str(self.position.pk),
            'pid': '0',
            'sip_account': '',
            'sip_password': '',
            'home_address': '家庭地址测试',
            'current_address': '现居地址测试',
            'contact': '紧急联系人测试',
            'contact_mobile': '13900139000',
            'desc': '',
        }, HTTP_X_REQUESTED_WITH='XMLHttpRequest')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['code'], 0)
        self.employee.refresh_from_db()
        self.assertEqual(self.employee.home_address, '家庭地址测试')
        self.assertEqual(self.employee.current_address, '现居地址测试')
        self.assertEqual(self.employee.contact, '紧急联系人测试')
        self.assertEqual(self.employee.contact_mobile, '13900139000')
