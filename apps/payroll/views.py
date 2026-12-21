from decimal import Decimal

from django import forms
from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db import models
from django.db.models import Count, Sum
from django.core.paginator import Paginator
from django.http import HttpResponseRedirect, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from django.views import View
from django.views.decorators.http import require_http_methods, require_POST
from django.contrib.auth.decorators import login_required, permission_required

from apps.payroll.models import PayrollPeriod, Payslip
from apps.payroll.services import PayrollGenerationService, generate_period_drafts, lock_period


def _page_json(request, queryset):
    try:
        limit = max(1, min(int(request.GET.get('limit', 20)), 100))
    except (TypeError, ValueError):
        return JsonResponse({'code': 1, 'msg': '分页参数无效'}, status=400)
    page = Paginator(queryset, limit).get_page(request.GET.get('page', 1))
    return JsonResponse({'code': 0, 'data': list(page), 'count': page.paginator.count,
                         'page': page.number, 'has_next': page.has_next()})


class PayrollDashboardView(LoginRequiredMixin, View):
    def get(self, request):
        manages_payroll = request.user.is_superuser or request.user.has_perm('user.manage_payroll')
        period_rows = PayrollPeriod.objects.annotate(
            payslip_count=Count('payslips') if manages_payroll else Count(
                'payslips',
                filter=models.Q(payslips__employee=request.user,
                                payslips__status__in=(Payslip.STATUS_CONFIRMED, Payslip.STATUS_PAID)),
            )
        )
        if not manages_payroll:
            period_rows = period_rows.filter(
                payslips__employee=request.user,
                payslips__status__in=(Payslip.STATUS_CONFIRMED, Payslip.STATUS_PAID),
            ).distinct()
        periods = period_rows.order_by('-year', '-month')[:6]
        latest_period = periods[0] if periods else None
        payslips = Payslip.objects.select_related('period', 'employee')
        if not manages_payroll:
            payslips = payslips.filter(
                employee=request.user, status__in=(Payslip.STATUS_CONFIRMED, Payslip.STATUS_PAID),
            )
        if latest_period:
            payslips = payslips.filter(period=latest_period)
        summary = payslips.aggregate(
            count=Count('id'),
            gross=Sum('gross_salary'),
            net=Sum('net_salary'),
            leave=Sum('leave_days'),
            overtime=Sum('overtime_hours'),
        )
        return render(request, 'payroll/dashboard.html', {
            'periods': periods,
            'latest_period': latest_period,
            'summary': {key: value or Decimal('0') for key, value in summary.items()},
            'recent_payslips': payslips.order_by('-updated_at')[:8],
        })


class PayrollPeriodListView(LoginRequiredMixin, View):
    def get(self, request):
        if not request.user.is_superuser and not request.user.has_perm('user.manage_payroll'):
            return JsonResponse({'code': 403, 'msg': '无权查看工资期间'}, status=403)
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return _page_json(request, PayrollPeriod.objects.annotate(payslip_count=Count('payslips')).values(
                'id', 'name', 'year', 'month', 'status', 'work_days', 'payslip_count'))
        return render(request, 'payroll/period_list.html', {
            'periods': PayrollPeriod.objects.annotate(payslip_count=Count('payslips')),
        })


class PayslipListView(LoginRequiredMixin, View):
    @method_decorator(never_cache)
    def get(self, request, own=False):
        period_id = request.GET.get('period')
        payslips = Payslip.objects.select_related('period', 'employee').order_by('-period__year', '-period__month', 'employee_id')
        manages_payroll = request.user.is_superuser or request.user.has_perm('user.manage_payroll')
        if not manages_payroll:
            own = True
        if own:
            payslips = payslips.filter(employee=request.user, status__in=(Payslip.STATUS_CONFIRMED, Payslip.STATUS_PAID))
        if period_id:
            payslips = payslips.filter(period_id=period_id) if period_id.isascii() and period_id.isdecimal() and len(period_id) <= 18 else payslips.none()
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return _page_json(request, payslips.values(
                'id', 'period_id', 'employee_id', 'gross_salary', 'net_salary', 'leave_days',
                'overtime_hours', 'status'))
        page = Paginator(payslips, 30).get_page(request.GET.get('page'))
        periods = PayrollPeriod.objects.all()
        if own:
            periods = periods.filter(payslips__employee=request.user,
                                     payslips__status__in=(Payslip.STATUS_CONFIRMED, Payslip.STATUS_PAID))
        return render(request, 'payroll/own_payslips.html' if own else 'payroll/payslip_list.html', {
            'payslips': page.object_list, 'page': page, 'own': own,
            'periods': periods, 'current_period_id': period_id or '',
        })


class PeriodForm(forms.Form):
    year = forms.IntegerField(min_value=1900, max_value=9999, label='年份')
    month = forms.IntegerField(min_value=1, max_value=12, label='月份')
    name = forms.CharField(max_length=50, required=False, label='期间名称')
    work_days = forms.DecimalField(min_value=Decimal('0.01'), max_value=31, max_digits=6, decimal_places=2, label='计薪工作日')
    leave_deduction_rate = forms.DecimalField(min_value=0, max_digits=6, decimal_places=2, label='请假系数')
    overtime_hour_rate = forms.DecimalField(min_value=0, max_digits=6, decimal_places=2, label='加班倍率')
    auto_generate = forms.BooleanField(required=False, label='期末自动生成草稿')


def feedback(request, message, route, *, data=None, error=False):
    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return JsonResponse({'code': int(error), 'msg': message, 'data': data}, status=400 if error else 200)
    (messages.error if error else messages.success)(request, message)
    if request.GET.get('embedded') == '1':
        route += '&embedded=1' if '?' in route else '?embedded=1'
    return HttpResponseRedirect(route)


def payroll_editor(request, route, title, form=None, *, saved=False):
    if request.GET.get('embedded') == '1':
        route += '&embedded=1' if '?' in route else '?embedded=1'
    return render(request, 'common/record_editor.html', {'title': title, 'return_url': route, 'form': form, 'saved': saved})


@login_required
@permission_required('user.manage_payroll', raise_exception=True)
@require_http_methods(['GET', 'POST'])
@never_cache
def create_period(request):
    route = reverse('payroll:period_list')
    title = '新增工资期间'
    defaults = {'work_days': '22', 'leave_deduction_rate': '1', 'overtime_hour_rate': '1.5'}
    if request.method == 'GET':
        today = timezone.localdate() if timezone.is_aware(timezone.now()) else timezone.now().date()
        return payroll_editor(request, route, title, PeriodForm(initial={**defaults, 'year': today.year, 'month': today.month}))
    values = request.POST.copy()
    for key, value in defaults.items():
        values.setdefault(key, value)
    form = PeriodForm(values)
    if not form.is_valid():
        if request.GET.get('drawer') == '1':
            return payroll_editor(request, route, title, form)
        return feedback(request, '请填写有效年月、计薪工作日和计算倍率', route, error=True)
    data = form.cleaned_data
    year, month = data.pop('year'), data.pop('month')
    data['name'] = data['name'] or f'{year}年{month}月'
    period, created = PayrollPeriod.objects.get_or_create(year=year, month=month, defaults=data)
    message = '工资期间已创建' if created else '工资期间已存在'
    if request.GET.get('drawer') == '1':
        messages.success(request, message)
        return payroll_editor(request, route, title, saved=True)
    return feedback(request, message, route, data={'id': period.pk})


@login_required
@require_POST
def generate_period(request, period_id):
    route = reverse('payroll:period_list')
    get_object_or_404(PayrollPeriod, pk=period_id)
    try:
        generated = generate_period_drafts(period_id)
    except ValidationError as exc:
        return feedback(request, '；'.join(exc.messages), route, error=True)
    return feedback(request, f'已生成 {len(generated)} 份工资单', reverse('payroll:payslip_list') + f'?period={period_id}',
                    data={'id': period_id, 'count': len(generated)})


@login_required
@require_POST
def confirm_period(request, period_id):
    route = reverse('payroll:period_list')
    get_object_or_404(PayrollPeriod, pk=period_id)
    try:
        lock_period(period_id)
    except ValidationError as exc:
        return feedback(request, '；'.join(exc.messages), route, error=True)
    return feedback(request, '工资单已确认并锁定，员工可查看本人工资单', route)


@login_required
@require_POST
@transaction.atomic
def mark_payslip_paid(request, payslip_id):
    payslip = get_object_or_404(Payslip.objects.select_for_update(), pk=payslip_id)
    route = reverse('payroll:payslip_list') + f'?period={payslip.period_id}'
    try:
        payslip.mark_paid()
    except ValidationError as exc:
        return feedback(request, '；'.join(exc.messages), route, error=True)
    return feedback(request, '工资单已标记为已发放', route, data={'id': payslip.pk})


@login_required
@never_cache
def preview_period(request, period_id):
    period = get_object_or_404(PayrollPeriod, pk=period_id)
    service = PayrollGenerationService(period)
    page = Paginator(service.employees(), 30).get_page(request.GET.get('page'))
    comparison = []
    for employee in page:
        try:
            slip, previous = service.calculate(employee)
        except ValidationError as exc:
            comparison.append((employee, None, None, None, '；'.join(exc.messages)))
        else:
            comparison.append((employee, previous, slip.net_salary,
                               slip.net_salary - previous if previous is not None else None, ''))
    return render(request, 'payroll/preview.html', {'period': period, 'page': page, 'comparison': comparison})


class DeductionForm(forms.ModelForm):
    social_security = forms.DecimalField(min_value=0, max_digits=12, decimal_places=2, label='社保')
    housing_fund = forms.DecimalField(min_value=0, max_digits=12, decimal_places=2, label='公积金')
    tax_amount = forms.DecimalField(min_value=0, max_digits=12, decimal_places=2, label='个税')

    class Meta:
        model = Payslip
        fields = ('social_security', 'housing_fund', 'tax_amount')


@login_required
@permission_required('user.manage_payroll', raise_exception=True)
@require_http_methods(['GET', 'POST'])
@never_cache
@transaction.atomic
def update_deductions(request, payslip_id):
    row = get_object_or_404(Payslip, pk=payslip_id)
    period = row.period
    title = '编辑工资扣款'
    if request.method == 'POST':
        period = PayrollPeriod.objects.select_for_update().get(pk=row.period_id)
        row.refresh_from_db()
    route = reverse('payroll:payslip_list') + f'?period={period.pk}'
    if period.status == PayrollPeriod.STATUS_LOCKED or row.status != Payslip.STATUS_DRAFT:
        return feedback(request, '仅能修改未锁定的工资草稿', route, error=True)
    if request.method == 'GET':
        return payroll_editor(request, route, title, DeductionForm(instance=row))
    form = DeductionForm(request.POST, instance=row)
    if not form.is_valid():
        if request.GET.get('drawer') == '1':
            return payroll_editor(request, route, title, form)
        return feedback(request, '请输入有效的非负扣款金额，最多两位小数', route, error=True)
    form.save()
    try:
        PayrollGenerationService(period).generate_for_employee(row.employee)
    except ValidationError as exc:
        transaction.set_rollback(True)
        if request.GET.get('drawer') == '1':
            form.add_error(None, exc)
            return payroll_editor(request, route, title, form)
        return feedback(request, '；'.join(exc.messages), route, error=True)
    if request.GET.get('drawer') == '1':
        messages.success(request, '扣款已保存，工资草稿已更新')
        return payroll_editor(request, route, title, saved=True)
    return feedback(request, '扣款已保存，工资草稿已更新', route)
