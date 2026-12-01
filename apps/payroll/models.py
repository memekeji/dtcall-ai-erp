from decimal import Decimal

from django.conf import settings
from django.db import models
from django.utils import timezone


class PayrollPeriod(models.Model):
    """工资期间"""

    STATUS_OPEN = 'open'
    STATUS_GENERATED = 'generated'
    STATUS_LOCKED = 'locked'

    STATUS_CHOICES = (
        (STATUS_OPEN, '待生成'),
        (STATUS_GENERATED, '已生成'),
        (STATUS_LOCKED, '已锁定'),
    )

    name = models.CharField(max_length=50, verbose_name='期间名称')
    year = models.PositiveSmallIntegerField(verbose_name='年份')
    month = models.PositiveSmallIntegerField(verbose_name='月份')
    work_days = models.DecimalField(
        max_digits=6,
        decimal_places=2,
        default=Decimal('22'),
        verbose_name='计薪工作日',
    )
    leave_deduction_rate = models.DecimalField(
        max_digits=6,
        decimal_places=2,
        default=Decimal('1'),
        verbose_name='请假扣款系数',
    )
    overtime_hour_rate = models.DecimalField(
        max_digits=6,
        decimal_places=2,
        default=Decimal('1.5'),
        verbose_name='加班小时倍率',
    )
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default=STATUS_OPEN,
        verbose_name='状态',
    )
    auto_generate = models.BooleanField('期末自动生成草稿', default=False)
    generated_at = models.DateTimeField(null=True, blank=True, verbose_name='生成时间')
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')
    updated_at = models.DateTimeField(auto_now=True, verbose_name='更新时间')

    class Meta:
        db_table = 'payroll_period'
        verbose_name = '工资期间'
        verbose_name_plural = verbose_name
        unique_together = ('year', 'month')
        ordering = ['-year', '-month']

    def __str__(self):
        return self.name


class Payslip(models.Model):
    """员工工资单"""

    STATUS_DRAFT = 'draft'
    STATUS_CONFIRMED = 'confirmed'
    STATUS_PAID = 'paid'

    STATUS_CHOICES = (
        (STATUS_DRAFT, '草稿'),
        (STATUS_CONFIRMED, '已确认'),
        (STATUS_PAID, '已发放'),
    )

    period = models.ForeignKey(
        PayrollPeriod,
        on_delete=models.CASCADE,
        related_name='payslips',
        verbose_name='工资期间',
    )
    employee = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='payslips',
        verbose_name='员工',
    )
    department_id = models.IntegerField(default=0, verbose_name='部门ID')
    position_name = models.CharField(max_length=100, blank=True, default='', verbose_name='岗位')

    base_salary = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0'), verbose_name='基本工资')
    leave_days = models.DecimalField(max_digits=8, decimal_places=2, default=Decimal('0'), verbose_name='请假天数')
    leave_deduction = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0'), verbose_name='请假扣款')
    overtime_hours = models.DecimalField(max_digits=8, decimal_places=2, default=Decimal('0'), verbose_name='加班小时')
    overtime_amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0'), verbose_name='加班工资')
    reward_amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0'), verbose_name='奖励金额')
    punishment_amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0'), verbose_name='惩罚金额')
    social_security = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0'), verbose_name='社保扣款')
    housing_fund = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0'), verbose_name='公积金扣款')
    tax_amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0'), verbose_name='个税')
    gross_salary = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0'), verbose_name='应发工资')
    net_salary = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0'), verbose_name='实发工资')

    linked_approvals = models.ManyToManyField(
        'approval.Approval',
        blank=True,
        related_name='payroll_payslips',
        verbose_name='关联审批',
    )
    source_snapshot = models.JSONField(default=dict, blank=True, verbose_name='来源快照')
    smart_summary = models.TextField(blank=True, default='', verbose_name='智能财务摘要')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_DRAFT, verbose_name='状态')
    paid_at = models.DateTimeField(null=True, blank=True, verbose_name='发放时间')
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')
    updated_at = models.DateTimeField(auto_now=True, verbose_name='更新时间')

    class Meta:
        db_table = 'payroll_payslip'
        verbose_name = '员工工资单'
        verbose_name_plural = verbose_name
        unique_together = ('period', 'employee')
        ordering = ['-period__year', '-period__month', 'employee_id']

    def __str__(self):
        return f'{self.period.name} - {self.employee}'

    def mark_paid(self):
        from django.core.exceptions import ValidationError

        if self.status == self.STATUS_PAID:
            return
        if self.status != self.STATUS_CONFIRMED:
            raise ValidationError('请先确认工资单，再登记发放')
        self.status = self.STATUS_PAID
        self.paid_at = timezone.now()
        self.save(update_fields=['status', 'paid_at', 'updated_at'])
