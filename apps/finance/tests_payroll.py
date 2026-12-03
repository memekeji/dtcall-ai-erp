from datetime import date, timedelta
from unittest.mock import patch
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase

from apps.approval.models import Approval, ApprovalFlow, ApprovalType
from apps.department.models import Department
from apps.user.models.employee import EmployeeContract, RewardPunishment


class PayrollGenerationTests(TestCase):
    def setUp(self):
        user_model = get_user_model()
        self.department = Department.objects.create(
            name='财务部',
            code='FIN-PAYROLL',
            status=1,
        )
        self.employee = user_model.objects.create_user(
            username='payroll-user',
            password='pw',
            name='工资测试员工',
            did=self.department.id,
            status=1,
        )
        EmployeeContract.objects.create(
            employee=self.employee,
            contract_type='fixed',
            contract_number='PAY-2026-001',
            start_date=date(2026, 1, 1),
            end_date=date(2026, 12, 31),
            salary=Decimal('10000.00'),
            position='会计',
            department=self.department,
            status='active',
        )

        leave_type = ApprovalType.objects.create(name='请假审批', code='leave')
        overtime_type = ApprovalType.objects.create(name='加班审批', code='overtime')
        leave_flow = ApprovalFlow.objects.create(
            name='请假审批流程',
            code='PAYROLL_LEAVE',
            approval_type=leave_type,
        )
        overtime_flow = ApprovalFlow.objects.create(
            name='加班审批流程',
            code='PAYROLL_OVERTIME',
            approval_type=overtime_type,
        )
        Approval.objects.create(
            title='请假申请',
            flow=leave_flow,
            type_id=leave_type.id,
            applicant_id=self.employee.id,
            status=2,
            content='{"start_date":"2026-07-08","end_date":"2026-07-09","days":2}',
        )
        Approval.objects.create(
            title='加班申请',
            flow=overtime_flow,
            type_id=overtime_type.id,
            applicant_id=self.employee.id,
            status=2,
            content='{"date":"2026-07-18","hours":6}',
        )
        RewardPunishment.objects.create(
            employee=self.employee,
            type='reward',
            level='monetary',
            title='项目奖励',
            reason='月度项目达成',
            amount=Decimal('300.00'),
            effective_date=date(2026, 7, 15),
            executor=self.employee,
        )

    def test_generate_payslip_links_attendance_approvals_and_financial_totals(self):
        from apps.payroll.services import PayrollGenerationService
        from apps.payroll.models import PayrollPeriod, Payslip

        period = PayrollPeriod.objects.create(
            name='2026年7月',
            year=2026,
            month=7,
            work_days=Decimal('22'),
            leave_deduction_rate=Decimal('1'),
            overtime_hour_rate=Decimal('1.5'),
        )

        payslip = PayrollGenerationService(period).generate_for_employee(self.employee)

        self.assertEqual(payslip.status, Payslip.STATUS_DRAFT)
        self.assertEqual(payslip.base_salary, Decimal('10000.00'))
        self.assertEqual(payslip.leave_days, Decimal('2.00'))
        self.assertEqual(payslip.overtime_hours, Decimal('6.00'))
        self.assertEqual(payslip.reward_amount, Decimal('300.00'))
        self.assertEqual(payslip.gross_salary, Decimal('10811.36'))
        self.assertEqual(payslip.net_salary, Decimal('9902.27'))
        self.assertEqual(payslip.linked_approvals.count(), 2)
        self.assertIn('净薪低于应发', payslip.smart_summary)

    def test_generation_is_idempotent_for_employee_and_period(self):
        from apps.payroll.services import PayrollGenerationService
        from apps.payroll.models import PayrollPeriod, Payslip

        period = PayrollPeriod.objects.create(
            name='2026年7月',
            year=2026,
            month=7,
        )
        service = PayrollGenerationService(period)

        first = service.generate_for_employee(self.employee)
        second = service.generate_for_employee(self.employee)

        self.assertEqual(first.id, second.id)
        self.assertEqual(Payslip.objects.filter(period=period, employee=self.employee).count(), 1)

    def test_month_end_automation_preview_and_confirmation_preserve_sources(self):
        from django.core.exceptions import ValidationError
        from django.core.management import call_command
        from django.utils import timezone
        from apps.oa.models import AttendanceDay
        from apps.payroll.models import PayrollPeriod, Payslip
        from apps.payroll.services import PayrollGenerationService, generate_period_drafts, lock_period

        period = PayrollPeriod.objects.create(name='2026年7月', year=2026, month=7, auto_generate=True)
        now = timezone.now()
        day = AttendanceDay.objects.create(employee=self.employee, department_id=self.department.pk,
            work_date=date(2026, 7, 8), starts_at=now, ends_at=now + timedelta(hours=1), locked_at=now,
            result={'worked': True, 'leave_days': '1', 'overtime_hours': '0', 'visit_ids': [7]})
        with self.assertRaisesMessage(ValidationError, '请先确认'):
            Payslip(period=period, employee=self.employee).mark_paid()
        preview, previous = PayrollGenerationService(period).calculate(self.employee)
        self.assertIsNone(previous)
        self.assertEqual(preview.source_snapshot['attendance'][0]['id'], day.pk)
        self.assertFalse(period.payslips.exists())
        with patch('apps.oa.management.commands.process_workforce.local_time',
                                               return_value=now.replace(year=2026, month=8, day=2)):
            call_command('process_workforce')
            call_command('process_workforce')
        slip = period.payslips.get(employee=self.employee)
        self.assertEqual(slip.leave_days, Decimal('2.00'))
        self.assertEqual(slip.source_snapshot['attendance_totals']['field_days'], 1)
        EmployeeContract.objects.filter(employee=self.employee).update(salary=12000)
        with self.assertRaisesMessage(ValidationError, '重新生成'):
            lock_period(period.pk)
        generate_period_drafts(period.pk)
        lock_period(period.pk)
        EmployeeContract.objects.filter(employee=self.employee).update(salary=15000)
        with self.assertRaisesMessage(ValidationError, '已锁定'):
            generate_period_drafts(period.pk)
        slip.refresh_from_db()
        self.assertEqual(slip.base_salary, Decimal('12000'))
        self.assertEqual(slip.status, Payslip.STATUS_CONFIRMED)
