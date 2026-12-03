from datetime import time, timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings
from django.utils import timezone


@override_settings(CACHES={'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
                                      'LOCATION': 'workforce-test-isolated'}})
class WorkforceTests(TestCase):
    def setUp(self):
        cache.clear()
        self.employee = get_user_model().objects.create_user(username='worker', did=1, status=1)
        self.manager = get_user_model().objects.create_user(username='manager', did=1, status=1, is_superuser=True)

    def test_punch_retry_preserves_original_and_locked_day(self):
        from apps.oa.models import AttendanceDay, AttendancePunch
        from apps.oa.workforce import punch, settle_day

        now = timezone.now()
        day = AttendanceDay.objects.create(employee=self.employee, department_id=1,
                                           work_date=now.date(), starts_at=now - timedelta(hours=1),
                                           ends_at=now + timedelta(hours=1))
        first = punch(day.pk, self.employee, 'in')
        self.assertEqual(punch(day.pk, self.employee, 'in').pk, first.pk)
        punch(day.pk, self.employee, 'out')
        with patch('apps.oa.workforce.timezone.now', return_value=now + timedelta(hours=2)):
            settled = settle_day(day.pk, self.manager)
        self.assertTrue(settled.locked_at)
        self.assertEqual(settled.result['late'], True)
        self.assertEqual(settled.result['early'], True)
        self.assertEqual(AttendancePunch.objects.filter(day=day).count(), 2)
        with self.assertRaises(ValidationError):
            punch(day.pk, self.employee, 'in')

    def test_flex_shift_preserves_hours_and_rule_snapshot_for_settlement(self):
        from apps.oa.models import AttendanceRule
        from apps.oa.workforce import assign_shift, punch, settle_day

        rule = AttendanceRule.objects.create(name='Flex', starts=time(9), ends=time(17),
                                              flex_before=60, flex_after=60)
        for offset, expected_hours in ((-45, 8), (45, 8)):
            with self.subTest(offset=offset):
                date = timezone.now().date() + timedelta(days=offset)
                day = assign_shift(self.employee, date, rule, respect_weekdays=False)
                start = day.starts_at + timedelta(minutes=offset)
                end = start + timedelta(hours=expected_hours)
                with patch('apps.oa.workforce.timezone.now', return_value=start):
                    punch(day.pk, self.employee, 'in')
                with patch('apps.oa.workforce.timezone.now', return_value=end - timedelta(minutes=1)):
                    with self.assertRaises(ValidationError):
                        settle_day(day.pk, self.manager)
                with patch('apps.oa.workforce.timezone.now', return_value=end):
                    punch(day.pk, self.employee, 'out')
                    result = settle_day(day.pk, self.manager).result
                self.assertFalse(result['late'])
                self.assertFalse(result['early'])
                self.assertEqual(result['expected_end'], end.isoformat())
                rule.flex_before = rule.flex_after = 0
                with self.assertRaises(ValidationError):
                    assign_shift(self.employee, date, rule)
                rule.flex_before = rule.flex_after = 60

    def test_rotation_repeats_rest_and_overnight_then_allows_one_day_override(self):
        from django.urls import reverse
        from apps.oa.models import AttendanceDay, AttendanceRule

        day_rule = AttendanceRule.objects.create(name='Day', starts=time(8), ends=time(16))
        night_rule = AttendanceRule.objects.create(name='Night', starts=time(19), ends=time(3))
        start = timezone.now().date() + timedelta(days=1)
        path = reverse('workforce_editor_attendance_manage_schedule') + '?drawer=1'
        self.client.force_login(self.manager)
        self.assertContains(self.client.get(path), 'name="rotation_14"')
        data = {'rule': day_rule.pk, 'employee': self.employee.pk, 'start': start.isoformat(),
                'end': (start + timedelta(days=4)).isoformat()}
        bad = self.client.post(path, {**data, 'rotation_3': night_rule.pk})
        self.assertTrue(bad.context['form'].non_field_errors())
        self.assertFalse(AttendanceDay.objects.exists())
        self.assertContains(self.client.post(path, {**data, 'rotation_2': night_rule.pk, 'rotation_3': 'rest'}), 'data-editor-saved')
        rows = list(AttendanceDay.objects.order_by('work_date'))
        self.assertEqual([(row.rule_snapshot['name'], row.rest) for row in rows],
                         [('Day', False), ('Night', False), ('Day', True), ('Day', False), ('Night', False)])
        self.assertEqual(rows[1].ends_at - rows[1].starts_at, timedelta(hours=8))
        response = self.client.post(path, {**data, 'end': data['start'], 'custom_start': '10:15', 'custom_end': '14:30'})
        self.assertContains(response, 'data-editor-saved')
        rows[0].refresh_from_db()
        self.assertEqual(rows[0].ends_at - rows[0].starts_at, timedelta(hours=4, minutes=15))

    def test_visit_creates_one_crm_activity_and_checks_customer_scope(self):
        from apps.crm.models import SalesActivity
        from apps.customer.models import Customer
        from apps.oa.models import FieldVisit
        from apps.oa.workforce import visit_checkin

        customer = Customer.objects.create(name='客户', belong_uid=self.employee.pk)
        now = timezone.now()
        visit = FieldVisit.objects.create(employee=self.employee, department_id=1, customer=customer,
                                          purpose='现场沟通', address='客户办公室',
                                          starts_at=now - timedelta(minutes=10), ends_at=now + timedelta(hours=1))
        with self.assertRaises(FieldVisit.DoesNotExist):
            visit_checkin(visit.pk, self.manager, 31, 121, 10)
        first = visit_checkin(visit.pk, self.employee, 31, 121, 10)
        self.assertEqual(visit_checkin(visit.pk, self.employee, 31, 121, 10).pk, first.pk)
        self.assertEqual(SalesActivity.objects.filter(customer=customer).count(), 1)

    def test_visitor_cannot_enter_before_host_confirmation(self):
        from apps.oa.models import VisitorAppointment
        from apps.oa.workforce import transition_visitor

        now = timezone.now()
        visit = VisitorAppointment.objects.create(host=self.employee, department_id=1, created_by=self.employee,
                                                  visitor_name='李女士', purpose='会议', starts_at=now,
                                                  ends_at=now + timedelta(hours=1))
        with self.assertRaises(ValidationError):
            transition_visitor(visit.pk, self.manager, 'arrived')
        transition_visitor(visit.pk, self.employee, 'confirmed')
        transition_visitor(visit.pk, self.manager, 'arrived')
        self.assertTrue(transition_visitor(visit.pk, self.manager, 'departed').departed_at)

    def test_payroll_uses_business_date_and_ignores_unclassified_approval(self):
        from apps.approval.models import Approval, ApprovalType
        from apps.payroll.models import PayrollPeriod
        from apps.payroll.services import PayrollGenerationService

        leave = ApprovalType.objects.create(name='请假', code='leave')
        Approval.objects.create(title='请假', type_id=leave.pk, applicant_id=self.employee.pk,
                                content='{"start_date":"2020-01-31","end_date":"2020-02-01","days":2}', status=2)
        Approval.objects.create(title='客户合同包含请假条款', applicant_id=self.employee.pk,
                                content='{"date":"2020-01-31","days":20}', status=2)
        period = PayrollPeriod.objects.create(name='测试', year=2020, month=1)
        self.assertEqual(PayrollGenerationService(period).generate_for_employee(self.employee).leave_days, 1)

    def test_approved_correction_and_reviewed_visit_feed_locked_attendance(self):
        from apps.approval.services.business_approval import process_business_approval
        from apps.customer.models import Customer
        from apps.oa.models import AttendanceDay, FieldVisit
        from apps.oa.workforce import finish_visit, request_correction, review_visit, settle_day, visit_checkin

        now = timezone.now()
        day = AttendanceDay.objects.create(employee=self.employee, department_id=1, work_date=now.date(),
                                           starts_at=now - timedelta(hours=1), ends_at=now + timedelta(hours=1))
        correction = request_correction(day.pk, self.employee, 'in', day.starts_at, '办公手机故障')
        self.assertIn('办公手机故障', correction.approval.content)
        self.assertEqual(process_business_approval(correction.approval, self.manager, 'approve').status, 2)
        customer = Customer.objects.create(name='现场客户', belong_uid=self.employee.pk)
        visit = FieldVisit.objects.create(employee=self.employee, customer=customer, department_id=1,
                                          purpose='验收', address='现场', starts_at=day.starts_at, ends_at=day.ends_at)
        visit_checkin(visit.pk, self.employee, 31, 121, 5)
        with patch('apps.oa.workforce.timezone.now', return_value=day.ends_at + timedelta(hours=2)):
            with self.assertRaisesMessage(ValidationError, '请先审核'):
                settle_day(day.pk, self.manager)
        finish_visit(visit.pk, self.employee, '已验收', '交付回访')
        review_visit(visit.pk, self.manager, True, '已核对')
        with patch('apps.oa.workforce.timezone.now', return_value=day.ends_at + timedelta(hours=2)):
            settled = settle_day(day.pk, self.manager)
        self.assertEqual(settled.result['visit_ids'], [visit.pk])
        self.assertEqual(settled.result['approval_ids'], [correction.approval_id])
        self.assertFalse(settled.result['absent'])

    @override_settings(STORAGES={
        'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
        'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'},
    })
    def test_department_permissions_and_self_service_wages(self):
        from django.contrib.auth.models import Permission
        from apps.oa.models import AttendanceDay
        from apps.payroll.models import PayrollPeriod, Payslip

        from django.contrib.contenttypes.models import ContentType
        content_type = ContentType.objects.get_for_model(self.employee)
        for code in ('view_attendance', 'view_own_payslip', 'manage_attendance'):
            perm, _ = Permission.objects.get_or_create(content_type=content_type, codename=code, defaults={'name': code})
            self.employee.user_permissions.add(perm)
        now = timezone.now()
        foreign = AttendanceDay.objects.create(employee=self.manager, department_id=2, work_date=now.date(),
                                                starts_at=now-timedelta(hours=4), ends_at=now-timedelta(hours=3))
        period = PayrollPeriod.objects.create(year=2020, month=1, name='2020年1月')
        Payslip.objects.create(period=period, employee=self.employee, status='confirmed')
        Payslip.objects.create(period=period, employee=self.manager, status='confirmed')
        self.client.force_login(self.employee)
        personal = self.client.get('/oa/attendance/')
        self.assertContains(personal, '个人办公')
        self.assertNotContains(personal, '/oa/attendance/manage/')
        self.assertEqual(self.client.post('/oa/attendance/manage/', {'action': 'settle', 'id': foreign.pk}).status_code, 404)
        self.assertEqual(self.client.get('/payroll/payslips/').status_code, 403)
        response = self.client.get('/payroll/mine/', HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertEqual([row['employee_id'] for row in response.json()['data']], [self.employee.pk])
        self.assertTemplateUsed(self.client.get('/payroll/mine/'), 'payroll/own_payslips.html')

    @override_settings(STORAGES={
        'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
        'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'},
    })
    def test_management_menu_and_visitor_status_filter(self):
        from apps.oa.models import VisitorAppointment
        from apps.user.models import Menu

        management = ('/oa/attendance/manage/', '/oa/visits/manage/', '/oa/visitors/desk/', '/oa/visitors/manage/')
        personal = ('/oa/attendance/', '/oa/visits/', '/oa/visitors/', '/payroll/mine/')
        self.assertEqual(dict(Menu.objects.filter(src__in=management + personal).values_list('src', 'pid_id')),
                         {**dict.fromkeys(management, 1107), **dict.fromkeys(personal, 1162)})
        self.client.force_login(self.employee)
        for url in management:
            self.assertEqual(self.client.get(url).status_code, 403, url)
        now = timezone.now()
        for status in ('confirmed', 'arrived'):
            VisitorAppointment.objects.create(host=self.manager, created_by=self.manager,
                                              visitor_name=status, purpose='test', status=status,
                                              starts_at=now, ends_at=now + timedelta(hours=1))
        self.client.force_login(self.manager)
        filtered = self.client.get('/oa/visitors/manage/', {'status': 'arrived'})
        self.assertContains(filtered, '人事管理')
        self.assertEqual([row.visitor_name for row in filtered.context['rows']], ['arrived'])

    def test_visitor_reminder_is_sent_once(self):
        from django.core.management import call_command
        from apps.message.models import Message
        from apps.oa.models import VisitorAppointment

        now = timezone.now()
        appointment = VisitorAppointment.objects.create(host=self.employee, department_id=1, created_by=self.manager,
            visitor_name='逾期访客', purpose='会议', starts_at=now-timedelta(hours=2), ends_at=now-timedelta(hours=1), status='arrived')
        call_command('process_workforce')
        call_command('process_workforce')
        appointment.refresh_from_db()
        self.assertIsNotNone(appointment.reminded_at)
        self.assertEqual(Message.objects.filter(related_object_type='visitor_appointment', related_object_id=appointment.pk).count(), 1)

    def test_manager_can_only_assign_a_customer_visible_to_the_employee(self):
        from django.contrib.auth.models import Permission
        from django.contrib.contenttypes.models import ContentType
        from apps.customer.models import Customer
        from apps.oa.models import FieldVisit

        perm, _ = Permission.objects.get_or_create(content_type=ContentType.objects.get_for_model(self.employee),
                                                   codename='view_field_visits', defaults={'name': '外出拜访'})
        self.employee.user_permissions.add(perm)
        private_customer = Customer.objects.create(name='员工不可见客户', belong_uid=self.manager.pk)
        customer = Customer.objects.create(name='员工客户', belong_uid=self.employee.pk)
        now = timezone.now()
        starts_at = timezone.make_aware(now) if timezone.is_naive(now) else now
        plan = {'action': 'create', 'assignee': self.employee.pk, 'purpose': '验收', 'address': '客户办公地',
                'starts_at': starts_at.isoformat(), 'ends_at': (starts_at + timedelta(hours=1)).isoformat()}
        self.client.force_login(self.manager)
        self.client.post('/oa/visits/manage/', {**plan, 'customer': private_customer.pk})
        self.assertFalse(FieldVisit.objects.exists())
        self.client.post('/oa/visits/manage/', {**plan, 'customer': customer.pk})
        self.assertEqual(FieldVisit.objects.get().employee_id, self.employee.pk)

    def test_visit_drawer_prefills_customer_and_keeps_validation_errors_in_place(self):
        from django.urls import reverse
        from apps.customer.models import Customer
        from apps.oa.models import FieldVisit

        path = reverse('workforce_editor_visits_create')
        customer = Customer.objects.create(name='Drawer customer', belong_uid=self.manager.pk)
        self.client.force_login(self.manager)
        listing = self.client.get(reverse('workforce_visits'), {'date': '2026-12-03'})
        self.assertContains(listing, path)
        self.assertNotContains(listing, 'name="purpose"')
        self.assertContains(self.client.get(path, {'customer': customer.pk, 'drawer': '1'}), 'name="purpose"')
        invalid = self.client.post(path + '?drawer=1', {'customer': customer.pk, 'purpose': 'Keep input'})
        self.assertContains(invalid, 'Keep input')
        self.assertTrue(invalid.context['form'].errors)
        now = timezone.now()
        response = self.client.post(path + '?drawer=1', {
            'customer': customer.pk, 'purpose': 'Saved in drawer', 'address': 'Office',
            'starts_at': now.isoformat(), 'ends_at': (now + timedelta(hours=1)).isoformat(),
        })
        self.assertContains(response, 'data-editor-saved')
        self.assertEqual(FieldVisit.objects.get().customer_id, customer.pk)

    def test_independent_form_routes_preserve_permissions(self):
        from django.urls import reverse

        paths = [reverse(name) for name in (
            'workforce_editor_attendance_manage_rule', 'workforce_editor_attendance_manage_schedule',
            'workforce_editor_visits_manage_create', 'workforce_editor_visitors_desk_create',
            'workforce_editor_visitors_manage_restrict', 'payroll:period_create',
        )]
        self.client.force_login(self.manager)
        for path in paths:
            with self.subTest(path=path):
                self.assertTemplateUsed(self.client.get(path), 'common/record_editor.html')
        self.client.force_login(self.employee)
        for path in paths:
            with self.subTest(path=path):
                self.assertIn(self.client.get(path).status_code, (403, 404))
