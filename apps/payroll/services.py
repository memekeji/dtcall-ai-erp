import json
import re
from calendar import monthrange
from datetime import date
from decimal import Decimal, ROUND_HALF_UP

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from apps.approval.models import Approval, ApprovalType
from apps.oa.workforce import local_time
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


def time_approvals(employee, start, end, *, excluded_dates=()):
    """Use business dates, with legacy undated requests attributed to submission day."""
    kinds = {'leave': {'leave', '请假', '休假', '请假审批'}, 'overtime': {'overtime', '加班', '加班审批'}}
    typed = {row.pk: kind for row in ApprovalType.objects.all() for kind, names in kinds.items()
             if row.code.lower() in names or row.name in names}
    approvals = Approval.objects.select_related('flow').filter(applicant_id=employee.pk, status=2).order_by('pk')
    values = []
    for approval in approvals:
        kind = typed.get(approval.type_id) or typed.get(approval.flow.approval_type_id if approval.flow else None)
        if not kind:
            continue
        payload = parse_content(approval.content)
        raw_date = payload.get('date') or payload.get('start_date')
        try:
            first = date.fromisoformat(raw_date) if raw_date else local_time(approval.create_time).date()
            last = date.fromisoformat(payload['end_date']) if payload.get('end_date') else first
        except (TypeError, ValueError):
            continue
        overlap = (min(end, last) - max(start, first)).days + 1
        overlap -= sum(max(start, first) <= day <= min(end, last) for day in excluded_dates)
        if overlap <= 0:
            continue
        keys = ('days', 'leave_days', 'duration_days') if kind == 'leave' else ('hours', 'overtime_hours', 'duration_hours')
        amount = number(next((payload[key] for key in keys if payload.get(key) is not None), 0))
        if amount.is_finite() and 0 < amount <= 1000:
            values.append((approval, kind, amount * overlap / ((last - first).days + 1)))
    return values


class PayrollGenerationService:
    def __init__(self, period):
        self.period = period
        self.start_date, self.end_date = period_bounds(period)

    def employees(self):
        return get_user_model().objects.filter(pk__in=EmployeeContract.objects.filter(
            start_date__lte=self.end_date, end_date__gte=self.start_date,
            status__in=('active', 'expired', 'terminated', 'renewed'),
        ).values('employee_id')).order_by('id')

    def generate_for_active_employees(self):
        return [self.generate_for_employee(employee) for employee in self.employees()]

    @transaction.atomic
    def generate_for_employee(self, employee):
        self.period = PayrollPeriod.objects.select_for_update().get(pk=self.period.pk)
        if self.period.status == PayrollPeriod.STATUS_LOCKED:
            raise ValidationError('工资期间已锁定')
        payslip, _ = self.calculate(employee)
        if payslip.status == Payslip.STATUS_DRAFT:
            payslip.save()
            payslip.linked_approvals.set(payslip.source_snapshot['approval_ids'])
        return payslip

    def calculate(self, employee):
        from apps.oa.models import AttendanceDay

        payslip = Payslip.objects.filter(period=self.period, employee=employee).first()
        if payslip is None:
            payslip = Payslip(period=self.period, employee=employee)
        previous = payslip.net_salary if payslip.pk else None
        if payslip.status != Payslip.STATUS_DRAFT:
            return payslip, previous
        days = list(AttendanceDay.objects.filter(employee=employee, work_date__range=(self.start_date, self.end_date)))
        if any(not day.locked_at for day in days):
            raise ValidationError(f'{employee}存在未锁定的考勤，请先完成日结')

        contract = self._active_contract(employee)
        base_salary = money(contract.salary if contract else Decimal('0'))
        inputs = time_approvals(employee, self.start_date, self.end_date,
                                excluded_dates={day.work_date for day in days})
        leave_days = sum((value for _, kind, value in inputs if kind == 'leave'), Decimal('0'))
        overtime_hours = sum((value for _, kind, value in inputs if kind == 'overtime'), Decimal('0'))
        leave_days += sum(number(day.result.get('leave_days', 0)) for day in days)
        overtime_hours += sum(number(day.result.get('overtime_hours', 0)) for day in days)
        approval_ids = {approval.pk for approval, _, _ in inputs} | {
            pk for day in days for pk in day.result.get('approval_ids', [])
        }
        reward_amount, punishment_amount = self._reward_punishment(employee)

        work_days = self.period.work_days or Decimal('22')
        daily_salary = base_salary / work_days if work_days else Decimal('0')
        hourly_salary = daily_salary / Decimal('8')
        leave_deduction = money(daily_salary * leave_days * self.period.leave_deduction_rate)
        overtime_amount = money(hourly_salary * overtime_hours * self.period.overtime_hour_rate)
        gross_salary = money(base_salary + reward_amount + overtime_amount)
        net_salary = money(gross_salary - leave_deduction - punishment_amount - payslip.social_security - payslip.housing_fund - payslip.tax_amount)
        if any(abs(amount) >= Decimal('10000000000') for amount in (
            leave_deduction, overtime_amount, reward_amount, punishment_amount, gross_salary, net_salary,
        )):
            raise ValidationError(f'{employee}的工资金额超出系统范围，请核对计薪参数')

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
            'employee_name': employee.name or employee.username,
            'department_id': payslip.department_id, 'position_name': payslip.position_name,
            'approval_ids': sorted(approval_ids),
            'period': {'year': self.period.year, 'month': self.period.month},
            'attendance': [{'id': day.pk, 'date': day.work_date.isoformat(), **day.result} for day in days],
            'attendance_totals': {
                **{key: sum(bool(day.result.get(key)) for day in days)
                   for key in ('worked', 'late', 'early', 'absent', 'incomplete', 'rest')},
                'field_days': sum(bool(day.result.get('visit_ids')) for day in days),
                'scheduled_days': sum(not day.rest for day in days),
            },
            'calculation': {'version': 1, 'work_days': str(work_days), 'base_salary': str(base_salary),
                            'leave_rate': str(self.period.leave_deduction_rate),
                            'overtime_rate': str(self.period.overtime_hour_rate),
                            'reward': str(reward_amount), 'punishment': str(punishment_amount),
                            'social_security': str(payslip.social_security), 'housing_fund': str(payslip.housing_fund),
                            'tax_amount': str(payslip.tax_amount)},
        }
        payslip.smart_summary = self._build_smart_summary(payslip)
        return payslip, previous

    def _active_contract(self, employee):
        return (
            EmployeeContract.objects
            .filter(
                employee=employee,
                status__in=('active', 'expired', 'terminated', 'renewed'),
                start_date__lte=self.end_date,
                end_date__gte=self.start_date,
            )
            .order_by('-start_date', '-id')
            .first()
        )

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
        if not payslip.source_snapshot['attendance']:
            notes.append('本期无排班日结，复核考勤覆盖范围')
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


@transaction.atomic
def generate_period_drafts(period_id, *, automatic=False):
    period = PayrollPeriod.objects.select_for_update().get(pk=period_id)
    if automatic and (not period.auto_generate or period.generated_at or period.status != PayrollPeriod.STATUS_OPEN):
        return []
    if period.status == PayrollPeriod.STATUS_LOCKED:
        raise ValidationError('工资期间已锁定')
    service = PayrollGenerationService(period)
    period.payslips.filter(status=Payslip.STATUS_DRAFT).exclude(employee__in=service.employees()).delete()
    generated = service.generate_for_active_employees()
    if not generated:
        raise ValidationError('期间内没有有效员工合同，请核对合同日期')
    period.status = PayrollPeriod.STATUS_GENERATED
    period.generated_at = timezone.now()
    period.save(update_fields=['status', 'generated_at', 'updated_at'])
    return generated


@transaction.atomic
def lock_period(period_id):
    period = PayrollPeriod.objects.select_for_update().get(pk=period_id)
    if period.status == PayrollPeriod.STATUS_LOCKED:
        return
    if period.status != PayrollPeriod.STATUS_GENERATED or not period.payslips.exists():
        raise ValidationError('请先生成并核对本期工资单')
    service = PayrollGenerationService(period)
    drafts = period.payslips.filter(status=Payslip.STATUS_DRAFT).select_related('employee')
    employee_ids = set(service.employees().values_list('pk', flat=True))
    draft_ids = set(drafts.values_list('employee_id', flat=True))
    preserved_ids = set(period.payslips.exclude(status=Payslip.STATUS_DRAFT).values_list('employee_id', flat=True))
    if draft_ids != employee_ids - preserved_ids:
        raise ValidationError('计薪人员已变化，请先重新生成工资单并处理失效草稿')
    for draft in drafts:
        recalculated, _ = service.calculate(draft.employee)
        if draft.net_salary < 0 or not draft.source_snapshot.get('contract_id'):
            raise ValidationError(f'{draft.employee}缺少工资合同或实发金额为负，请核对草稿')
        if recalculated.source_snapshot != draft.source_snapshot or recalculated.net_salary != draft.net_salary:
            raise ValidationError(f'{draft.employee}的计薪数据已更新，请预览差异并重新生成')
    period.payslips.filter(status=Payslip.STATUS_DRAFT).update(status=Payslip.STATUS_CONFIRMED, updated_at=timezone.now())
    period.status = PayrollPeriod.STATUS_LOCKED
    period.save(update_fields=['status', 'updated_at'])
