from datetime import date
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
