from io import StringIO
from datetime import datetime, timezone

from django.core.management import call_command
from django.db import connection
from django.test import SimpleTestCase, TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from apps.department.models import Department
from apps.user.forms import EmployeeForm
from apps.user.models.position import Position
from apps.user.utils.date_utils import format_legacy_date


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

    def test_accepts_browser_date_input_and_saves_legacy_date_integer(self):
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
        self.assertEqual(employee.entry_time, 20260810)

        edit_form = EmployeeForm(instance=employee)
        self.assertEqual(edit_form['entry_time'].value().isoformat(), '2026-08-10')

        employee.is_superuser = True
        employee.save(update_fields=['is_superuser'])
        self.client.force_login(employee)
        response = self.client.get(reverse('user:admin_list'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['data'][0]['entry_time'], '2026-08-10')
