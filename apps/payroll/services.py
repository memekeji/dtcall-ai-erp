import json
import re
from calendar import monthrange
from datetime import date
from decimal import Decimal, ROUND_HALF_UP

from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Sum

from apps.approval.models import Approval
from apps.payroll.models import PayrollPeriod, Payslip
from apps.user.models.employee import EmployeeContract, RewardPunishment


MONEY = Decimal('0.01')


def money(value):
    return Decimal(value or 0).quantize(MONEY, rounding=ROUND_HALF_UP)


def number(value):
    try:
        return Decimal(str(value))
    except Exception:
        return Decimal('0')


def period_bounds(period):
    start = date(period.year, period.month, 1)
    end = date(period.year, period.month, monthrange(period.year, period.month)[1])
    return start, end


def parse_content(content):
    raw = (content or '').strip()
    if not raw:
        return {}
    try:
        data = json.loads(raw)
        return data if isinstance(data, dict) else {}
    except json.JSONDecodeError:
        pass

    parsed = {}
    day_match = re.search(r'(\d+(?:\.\d+)?)\s*(?:天|日)', raw)
    hour_match = re.search(r'(\d+(?:\.\d+)?)\s*(?:小时|时|h)', raw, re.IGNORECASE)
    if day_match:
        parsed['days'] = day_match.group(1)
    if hour_match:
        parsed['hours'] = hour_match.group(1)
    return parsed


def approval_kind(approval):
    haystack = ' '.join(
        str(value or '')
        for value in [
            approval.title,
            getattr(approval.flow, 'name', ''),
            getattr(getattr(approval.flow, 'approval_type', None), 'name', ''),
            getattr(getattr(approval.flow, 'approval_type', None), 'code', ''),
        ]
    ).lower()
    if any(keyword in haystack for keyword in ['overtime', '加班']):
        return 'overtime'
    if any(keyword in haystack for keyword in ['leave', '请假', '休假']):
        return 'leave'
    return ''


class PayrollGenerationService:
    def __init__(self, period):
        self.period = period
        self.start_date, self.end_date = period_bounds(period)

    def generate_for_active_employees(self):
        user_model = get_user_model()
        employees = user_model.objects.filter(status=1).order_by('id')
        return [self.generate_for_employee(employee) for employee in employees]

    @transaction.atomic
    def generate_for_employee(self, employee):
        payslip, created = Payslip.objects.get_or_create(
            period=self.period,
            employee=employee,
            defaults={
                'department_id': getattr(employee, 'did', 0) or 0,
                'position_name': getattr(employee, 'position_name', '') or '',
            },
        )
        if not created and payslip.status != Payslip.STATUS_DRAFT:
            return payslip

        contract = self._active_contract(employee)
        base_salary = money(contract.salary if contract else Decimal('0'))
        leave_days, overtime_hours, approvals = self._attendance_inputs(employee)
        reward_amount, punishment_amount = self._reward_punishment(employee)

        work_days = self.period.work_days or Decimal('22')
        daily_salary = base_salary / work_days if work_days else Decimal('0')
        hourly_salary = daily_salary / Decimal('8')
        leave_deduction = money(daily_salary * leave_days * self.period.leave_deduction_rate)
        overtime_amount = money(hourly_salary * overtime_hours * self.period.overtime_hour_rate)
        gross_salary = money(base_salary + reward_amount + overtime_amount)
        net_salary = money(gross_salary - leave_deduction - punishment_amount - payslip.social_security - payslip.housing_fund - payslip.tax_amount)

        payslip.department_id = getattr(employee, 'did', 0) or 0
        payslip.position_name = getattr(employee, 'position_name', '') or (contract.position if contract else '')
        payslip.base_salary = base_salary
        payslip.leave_days = leave_days.quantize(MONEY)
        payslip.leave_deduction = leave_deduction
        payslip.overtime_hours = overtime_hours.quantize(MONEY)
        payslip.overtime_amount = overtime_amount
        payslip.reward_amount = reward_amount
        payslip.punishment_amount = punishment_amount
        payslip.gross_salary = gross_salary
        payslip.net_salary = net_salary
        payslip.source_snapshot = {
            'contract_id': contract.id if contract else None,
            'approval_ids': [approval.id for approval in approvals],
            'period': {'year': self.period.year, 'month': self.period.month},
        }
        payslip.smart_summary = self._build_smart_summary(payslip)
        payslip.save()
        payslip.linked_approvals.set(approvals)
        return payslip

    def _active_contract(self, employee):
        return (
            EmployeeContract.objects
            .filter(
                employee=employee,
                status='active',
                start_date__lte=self.end_date,
                end_date__gte=self.start_date,
            )
            .order_by('-start_date', '-id')
            .first()
        )

    def _attendance_inputs(self, employee):
        approvals = list(
            Approval.objects
            .select_related('flow', 'flow__approval_type')
            .filter(
                applicant_id=employee.id,
                status=2,
                create_time__date__gte=self.start_date,
                create_time__date__lte=self.end_date,
            )
            .order_by('id')
        )
        leave_days = Decimal('0')
        overtime_hours = Decimal('0')
        linked = []
        for approval in approvals:
            kind = approval_kind(approval)
            if not kind:
                continue
            payload = parse_content(approval.content)
            if kind == 'leave':
                leave_days += number(payload.get('days') or payload.get('leave_days') or payload.get('duration_days'))
            elif kind == 'overtime':
                overtime_hours += number(payload.get('hours') or payload.get('overtime_hours') or payload.get('duration_hours'))
            linked.append(approval)
        return leave_days, overtime_hours, linked

    def _reward_punishment(self, employee):
        rows = (
            RewardPunishment.objects
            .filter(employee=employee, effective_date__gte=self.start_date, effective_date__lte=self.end_date)
            .values('type')
            .annotate(total=Sum('amount'))
        )
        reward = Decimal('0')
        punishment = Decimal('0')
        for row in rows:
            if row['type'] == 'reward':
                reward += row['total'] or Decimal('0')
            elif row['type'] == 'punishment':
                punishment += row['total'] or Decimal('0')
        return money(reward), money(punishment)

    def _build_smart_summary(self, payslip):
        notes = []
        if payslip.leave_days:
            notes.append(f'请假 {payslip.leave_days} 天，扣款 {payslip.leave_deduction} 元')
        if payslip.overtime_hours:
            notes.append(f'加班 {payslip.overtime_hours} 小时，计入 {payslip.overtime_amount} 元')
        if payslip.reward_amount:
            notes.append(f'奖励 {payslip.reward_amount} 元已计入')
        if payslip.net_salary < payslip.gross_salary:
            notes.append('净薪低于应发，请复核扣款、社保、公积金和个税')
        if not notes:
            notes.append('本期工资无异常波动')
        return '；'.join(notes)


def ensure_period(year, month):
    period, _ = PayrollPeriod.objects.get_or_create(
        year=year,
        month=month,
        defaults={'name': f'{year}年{month}月'},
    )
    return period
