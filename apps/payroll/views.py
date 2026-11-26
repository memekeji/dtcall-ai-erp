from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.db.models import Count, Sum
from django.core.paginator import Paginator
from django.http import HttpResponseRedirect, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views import View
from django.views.decorators.http import require_POST
from django.contrib.auth.decorators import login_required

from apps.payroll.models import PayrollPeriod, Payslip
from apps.payroll.services import PayrollGenerationService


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
        periods = PayrollPeriod.objects.annotate(payslip_count=Count('payslips')).order_by('-year', '-month')[:6]
        latest_period = PayrollPeriod.objects.order_by('-year', '-month').first()
        payslips = Payslip.objects.select_related('period', 'employee')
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
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return _page_json(request, PayrollPeriod.objects.annotate(payslip_count=Count('payslips')).values(
                'id', 'name', 'year', 'month', 'status', 'work_days', 'payslip_count'))
        return render(request, 'payroll/period_list.html', {
            'periods': PayrollPeriod.objects.annotate(payslip_count=Count('payslips')),
        })


class PayslipListView(LoginRequiredMixin, View):
    def get(self, request):
        period_id = request.GET.get('period')
        payslips = Payslip.objects.select_related('period', 'employee').order_by('-period__year', '-period__month', 'employee_id')
        if period_id:
            payslips = payslips.filter(period_id=period_id)
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return _page_json(request, payslips.values(
                'id', 'period_id', 'employee_id', 'gross_salary', 'net_salary', 'leave_days',
                'overtime_hours', 'status'))
        return render(request, 'payroll/payslip_list.html', {
            'payslips': payslips,
            'periods': PayrollPeriod.objects.order_by('-year', '-month'),
            'current_period_id': int(period_id) if str(period_id).isdigit() else 0,
        })


@login_required
@require_POST
def create_period(request):
    year = int(request.POST.get('year') or 0)
    month = int(request.POST.get('month') or 0)
    if not year or month < 1 or month > 12:
        messages.error(request, '请输入有效的工资年月')
        return redirect('payroll:period_list')
    period, created = PayrollPeriod.objects.get_or_create(
        year=year,
        month=month,
        defaults={
            'name': request.POST.get('name') or f'{year}年{month}月',
            'work_days': request.POST.get('work_days') or Decimal('22'),
            'leave_deduction_rate': request.POST.get('leave_deduction_rate') or Decimal('1'),
            'overtime_hour_rate': request.POST.get('overtime_hour_rate') or Decimal('1.5'),
        },
    )
    messages.success(request, '工资期间已创建' if created else '工资期间已存在')
    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return JsonResponse({'code': 0, 'msg': '工资期间已创建' if created else '工资期间已存在', 'data': {'id': period.pk}})
    return redirect('payroll:payslip_list' if not created else 'payroll:period_list')


@login_required
@require_POST
def generate_period(request, period_id):
    period = get_object_or_404(PayrollPeriod, pk=period_id)
    generated = PayrollGenerationService(period).generate_for_active_employees()
    period.status = PayrollPeriod.STATUS_GENERATED
    period.generated_at = period.generated_at or timezone.now()
    period.save(update_fields=['status', 'generated_at', 'updated_at'])
    messages.success(request, f'已生成 {len(generated)} 份工资单')
    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return JsonResponse({'code': 0, 'msg': f'已生成 {len(generated)} 份工资单', 'data': {'id': period.pk, 'count': len(generated)}})
    return HttpResponseRedirect(reverse('payroll:payslip_list') + f'?period={period.id}')


@login_required
@require_POST
def mark_payslip_paid(request, payslip_id):
    payslip = get_object_or_404(Payslip, pk=payslip_id)
    payslip.mark_paid()
    messages.success(request, '工资单已标记为已发放')
    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return JsonResponse({'code': 0, 'msg': '工资单已标记为已发放', 'data': {'id': payslip.pk}})
    return HttpResponseRedirect(request.META.get('HTTP_REFERER') or reverse('payroll:payslip_list'))
