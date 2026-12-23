"""Completion reports, receipts, scheduling, alerts and statistics views."""
import logging
from datetime import datetime, timedelta
from decimal import Decimal

from django.shortcuts import render, redirect
from django.views.decorators.http import require_POST
from django.http import JsonResponse
from django.db import transaction
from django.utils import timezone
from django.contrib import messages

from apps.user.models import Admin
from apps.user.department_scope import filter_employees_by_department

from ..access import (
    production_object_or_404,
    production_plan_scope,
    production_record_scope,
    production_task_scope,
)
from ..models import (
    Equipment,
    ProductionPlan,
    WorkCompletionReport,
    WorkCompletionRedFlush,
    ProductReceipt,
    OrderMaterialConfirmation,
    ResourceConsumption,
)
from ..forms import (
    WorkCompletionReportForm,
    WorkCompletionRedFlushForm,
    ProductReceiptForm,
    OrderMaterialConfirmationForm,
    ResourceConsumptionForm,
)
from ..services.material_flow_service import MaterialFlowError, MaterialFlowService
from ..services.scheduling_service import (
    SchedulingOptimizerService,
    GanttChartService,
    DeliveryPredictionService,
)
from ..services.monitoring_service import EquipmentMonitorService, AlertRuleService
from ..services.statistics_service import ProductionStatisticsService

from ._shared import (
    _build_equipment_monitor_context,
    _build_resource_consumption_payload,
    _get_paginated_queryset,
    _initialize_form_with_query_data,
    _posted_inventory_document,
    _saved_feedback,
    _style_production_form,
)

logger = logging.getLogger('apps.production.views')


def work_completion_report_list(request):
    """完工申报列表"""
    reports = WorkCompletionReport.objects.all()
    page_obj, context = _get_paginated_queryset(
        request, reports,
        search_fields=['code'],
        default_order='-create_time'
    )
    return render(request, 'production/completion_report/list.html', context)


def work_completion_report_add(request):
    """添加完工申报"""
    if request.method == 'POST':
        form = WorkCompletionReportForm(request.POST)
        _style_production_form(form)
        if form.is_valid():
            report = form.save(commit=False)
            report.created_by = request.user
            MaterialFlowService.ensure_document_code(report, 'WCR')
            report.save()
            _saved_feedback(request, '完工申报添加成功')
            return redirect('production:work_completion_report_list')
    else:
        form = WorkCompletionReportForm()
        _initialize_form_with_query_data(form, request, {'production_task': 'task'})
        _style_production_form(form)
    return render(request, 'production/completion_report/form.html',
                  {'form': form, 'action': '添加'})


def work_completion_report_edit(request, pk):
    """编辑完工申报"""
    report = production_object_or_404(request.user, WorkCompletionReport, pk=pk)
    if request.method == 'POST':
        form = WorkCompletionReportForm(request.POST, instance=report)
        _style_production_form(form)
        if form.is_valid():
            report = form.save(commit=False)
            if not report.created_by_id:
                report.created_by = request.user
            report.save()
            _saved_feedback(request, '完工申报编辑成功')
            return redirect('production:work_completion_report_list')
    else:
        form = WorkCompletionReportForm(instance=report)
        _style_production_form(form)
    return render(request, 'production/completion_report/form.html',
                  {'form': form, 'action': '编辑'})


def work_completion_report_approve(request, pk):
    """审核完工申报"""
    report = production_object_or_404(request.user, WorkCompletionReport, pk=pk)
    with transaction.atomic():
        report.status = 2
        report.approved_by = request.user
        report.approved_time = timezone.now()
        if not report.resource_consumption:
            report.resource_consumption = _build_resource_consumption_payload(report.production_task)
        report.save()

        task = report.production_task
        task.completed_quantity = report.reported_quantity
        task.qualified_quantity = report.qualified_quantity
        task.defective_quantity = report.defective_quantity
        task.update_task_status()

        receipt = report.product_receipts.order_by('-create_time').first()
        if receipt is None and report.qualified_quantity > 0:
            receipt = ProductReceipt(
                completion_report=report,
                production_plan=task.plan,
                receipt_date=report.report_date,
                receipt_quantity=report.qualified_quantity,
                storage_location='待确认库位',
                created_by=request.user,
            )
            MaterialFlowService.ensure_product_receipt_defaults(receipt)
            receipt.save()
    _saved_feedback(request, '完工申报已审核，并已同步任务进度与成品入库草稿')
    return redirect('production:work_completion_report_list')


def work_completion_report_red_flush(request, pk):
    """红冲完工申报"""
    report = production_object_or_404(request.user, WorkCompletionReport, pk=pk)
    if request.method == 'POST':
        form = WorkCompletionRedFlushForm(request.POST)
        _style_production_form(form)
        if form.is_valid():
            red_flush = form.save(commit=False)
            red_flush.completion_report = report
            red_flush.created_by = request.user
            red_flush.save()
            _saved_feedback(request, '红冲申请已提交')
            return redirect('production:work_completion_report_list')
    else:
        form = WorkCompletionRedFlushForm(initial={
            'code': f'HC-{report.code}',
            'completion_report': report,
            'red_flush_quantity': report.reported_quantity
        })
        _style_production_form(form)
    return render(request,
                  'production/completion_report/red_flush_form.html',
                  {'form': form,
                   'report': report})


def work_completion_red_flush_list(request):
    """完工红冲列表"""
    red_flushes = WorkCompletionRedFlush.objects.all()
    page_obj, context = _get_paginated_queryset(
        request, red_flushes,
        search_fields=['code', 'red_flush_reason'],
        default_order='-create_time'
    )
    return render(request, 'production/red_flush/list.html', context)


def work_completion_red_flush_add(request):
    """添加完工红冲"""
    if request.method == 'POST':
        form = WorkCompletionRedFlushForm(request.POST)
        _style_production_form(form)
        if form.is_valid():
            red_flush = form.save(commit=False)
            red_flush.created_by = request.user
            red_flush.save()
            _saved_feedback(request, '完工红冲添加成功')
            return redirect('production:work_completion_red_flush_list')
    else:
        form = WorkCompletionRedFlushForm()
        _initialize_form_with_query_data(form, request, {'completion_report': 'report'})
        _style_production_form(form)
    return render(request, 'production/red_flush/form.html',
                  {'form': form, 'action': '添加'})


def work_completion_red_flush_approve(request, pk):
    """审核完工红冲"""
    red_flush = production_object_or_404(request.user, WorkCompletionRedFlush, pk=pk)
    red_flush.status = 2
    red_flush.approved_by = request.user
    red_flush.approved_time = timezone.now()
    red_flush.save()
    _saved_feedback(request, '红冲已审核')
    return redirect('production:work_completion_red_flush_list')


def work_completion_red_flush_execute(request, pk):
    """执行完工红冲"""
    red_flush = production_object_or_404(request.user, WorkCompletionRedFlush, pk=pk)
    if red_flush.status == 2:
        executed_receipt_exists = red_flush.completion_report.product_receipts.filter(status=3).exists()
        if executed_receipt_exists:
            messages.error(request, '该完工申报已生成并执行成品入库，需先处理入库回退后再执行红冲')
            return redirect('production:work_completion_red_flush_list')
        with transaction.atomic():
            red_flush.status = 3
            red_flush.executed_time = timezone.now()
            red_flush.save()

            report = red_flush.completion_report
            report.status = 3
            report.save()

            task = report.production_task
            task.qualified_quantity = max(Decimal('0'), Decimal(str(task.qualified_quantity)) - Decimal(str(red_flush.red_flush_quantity)))
            task.completed_quantity = max(Decimal('0'), Decimal(str(task.completed_quantity)) - Decimal(str(red_flush.red_flush_quantity)))
            task.update_task_status()

            for receipt in report.product_receipts.filter(status__in=[1, 2]):
                receipt.receipt_quantity = max(Decimal('0'), Decimal(str(receipt.receipt_quantity)) - Decimal(str(red_flush.red_flush_quantity)))
                if receipt.receipt_quantity == 0:
                    receipt.status = 4
                    receipt.remarks = f'{receipt.remarks}\n因红冲 {red_flush.code} 自动取消。'.strip()
                    receipt.save(update_fields=['receipt_quantity', 'status', 'remarks', 'update_time'])
                else:
                    receipt.save(update_fields=['receipt_quantity', 'update_time'])

        _saved_feedback(request, '红冲已执行，并同步回退未入库的成品入库草稿')
    else:
        messages.error(request, '红冲未审核，不能执行')
    return redirect('production:work_completion_red_flush_list')


def product_receipt_list(request):
    """成品入库列表"""
    receipts = ProductReceipt.objects.select_related(
        'completion_report', 'production_plan', 'created_by', 'approved_by'
    ).all()
    page_obj, context = _get_paginated_queryset(
        request, receipts,
        search_fields=['code'],
        default_order='-create_time'
    )
    return render(request, 'production/product_receipt/list.html', context)


def product_receipt_add(request):
    """添加成品入库"""
    if request.method == 'POST':
        form = ProductReceiptForm(request.POST)
        _style_production_form(form)
        if form.is_valid():
            receipt = form.save(commit=False)
            receipt.created_by = request.user
            MaterialFlowService.ensure_product_receipt_defaults(receipt)
            receipt.save()
            _saved_feedback(request, '成品入库添加成功')
            return redirect('production:product_receipt_list')
    else:
        form = ProductReceiptForm()
        _initialize_form_with_query_data(form, request, {'completion_report': 'report', 'production_plan': 'plan'})
        _style_production_form(form)
    return render(request, 'production/product_receipt/form.html',
                  {'form': form, 'action': '添加'})


@transaction.atomic
def product_receipt_edit(request, pk):
    """编辑成品入库"""
    receipt = production_object_or_404(request.user, ProductReceipt.objects.select_for_update(), pk=pk)
    if receipt.status != 1:
        messages.error(request, '当前单据状态不允许该操作')
        return redirect('production:product_receipt_list')
    if request.method == 'POST':
        form = ProductReceiptForm(request.POST, instance=receipt)
        _style_production_form(form)
        if form.is_valid():
            receipt = form.save(commit=False)
            MaterialFlowService.ensure_product_receipt_defaults(receipt)
            receipt.save()
            _saved_feedback(request, '成品入库编辑成功')
            return redirect('production:product_receipt_list')
    else:
        form = ProductReceiptForm(instance=receipt)
        _style_production_form(form)
    return render(request, 'production/product_receipt/form.html',
                  {'form': form, 'action': '编辑'})


def product_receipt_detail(request, pk):
    """成品入库详情"""
    receipt = production_object_or_404(request.user,
        ProductReceipt.objects.select_related('completion_report', 'production_plan__product', 'created_by', 'approved_by'),
        pk=pk)
    product = receipt.production_plan.product if receipt.production_plan_id else None
    inventory_summary = None
    if product:
        inventory_summary = MaterialFlowService.get_inventory_summary(product.code, product.name)
    return render(request, 'production/product_receipt/detail.html', {
        'receipt': receipt,
        'inventory_document': _posted_inventory_document(request, receipt, inbound=True),
        'inventory_summary': inventory_summary,
    })


@require_POST
@transaction.atomic
def product_receipt_approve(request, pk):
    """审核成品入库"""
    receipt = production_object_or_404(request.user, ProductReceipt.objects.select_for_update(), pk=pk)
    if receipt.status != 1:
        messages.error(request, '当前单据状态不允许该操作')
        return redirect('production:product_receipt_list')
    try:
        receipt.unit_cost_snapshot = MaterialFlowService.product_receipt_inventory_item(receipt).standard_cost
    except MaterialFlowError as exc:
        messages.error(request, str(exc))
        return redirect('production:product_receipt_list')
    receipt.status = 2
    receipt.approved_by = request.user
    receipt.save()
    _saved_feedback(request, '成品入库已审核')
    return redirect('production:product_receipt_list')


@require_POST
def product_receipt_execute(request, pk):
    """执行成品入库"""
    receipt = production_object_or_404(request.user, ProductReceipt, pk=pk)
    try:
        MaterialFlowService.execute_product_receipt(receipt, request.user)
        _saved_feedback(request, '成品入库已执行并同步库存')
    except MaterialFlowError as exc:
        messages.error(request, str(exc))
    return redirect('production:product_receipt_list')


@require_POST
@transaction.atomic
def product_receipt_cancel(request, pk):
    """取消成品入库"""
    receipt = production_object_or_404(request.user, ProductReceipt.objects.select_for_update(), pk=pk)
    if receipt.status not in (1, 2):
        messages.error(request, '当前单据状态不允许该操作')
        return redirect('production:product_receipt_list')
    receipt.status = 4
    receipt.save()
    _saved_feedback(request, '成品入库已取消')
    return redirect('production:product_receipt_list')


def order_material_confirmation_list(request):
    """材料确认列表"""
    confirmations = OrderMaterialConfirmation.objects.all()
    page_obj, context = _get_paginated_queryset(
        request, confirmations,
        search_fields=[],
        default_order='-confirm_time'
    )
    return render(request, 'production/order_confirmation/list.html', context)


def order_material_confirmation_add(request):
    """添加材料确认"""
    if request.method == 'POST':
        form = OrderMaterialConfirmationForm(request.POST)
        _style_production_form(form)
        if form.is_valid():
            confirmation = form.save(commit=False)
            confirmation.confirmed_by = request.user
            confirmation.save()
            _saved_feedback(request, '材料确认添加成功')
            return redirect('production:order_material_confirmation_list')
    else:
        form = OrderMaterialConfirmationForm()
        _initialize_form_with_query_data(form, request, {'production_plan': 'plan', 'material_issue': 'issue'})
        _style_production_form(form)
    return render(request, 'production/order_confirmation/form.html',
                  {'form': form, 'action': '添加'})


def resource_consumption_list(request):
    """资源消耗列表"""
    consumptions = ResourceConsumption.objects.all()
    page_obj, context = _get_paginated_queryset(
        request, consumptions,
        search_fields=['resource_name'],
        default_order='-consumption_time'
    )
    return render(
        request,
        'production/resource_consumption/list.html',
        context)


def resource_consumption_add(request):
    """添加资源消耗"""
    if request.method == 'POST':
        form = ResourceConsumptionForm(request.POST)
        _style_production_form(form)
        if form.is_valid():
            consumption = form.save(commit=False)
            consumption.created_by = request.user
            consumption.save()
            _saved_feedback(request, '资源消耗添加成功')
            return redirect('production:resource_consumption_list')
    else:
        form = ResourceConsumptionForm()
        _initialize_form_with_query_data(form, request, {'production_task': 'task'})
        _style_production_form(form)
    return render(request,
                  'production/resource_consumption/form.html',
                  {'form': form,
                   'action': '添加'})


def resource_scheduling(request):
    """智能资源调度页面"""
    SchedulingOptimizerService(user=request.user)
    today = timezone.now().date()

    equipment_usage = []
    visible_equipment = production_record_scope(request.user, Equipment)
    visible_tasks = production_task_scope(request.user)
    for equipment in visible_equipment.filter(status=1):
        tasks = visible_tasks.filter(
            equipment=equipment,
            status__in=[1, 2]
        ).order_by('plan_start_time')[:5]

        equipment_usage.append({'equipment': equipment, 'task_count': visible_tasks.filter(
            equipment=equipment, status__in=[1, 2]).count(), 'current_tasks': list(tasks)})

    user_workload = []
    users = filter_employees_by_department(
        Admin.objects.filter(is_active=True), request.user).distinct()[:10]
    if request.user.is_authenticated and not users.filter(pk=request.user.pk).exists():
        users = list(users) + [request.user]
    for user in users:
        active_tasks = visible_tasks.filter(
            assignee=user,
            status=2
        ).count()

        user_workload.append({
            'user': user,
            'active_tasks': active_tasks
        })

    context = {
        'equipment_usage': equipment_usage,
        'user_workload': user_workload,
        'strategies': [
            ('hybrid', '综合优化'),
            ('priority', '优先级优先'),
            ('equipment', '设备均衡'),
        ],
        'default_start_date': today,
        'default_end_date': today + timedelta(days=14),
        'plan_options': production_plan_scope(request.user).filter(
            status__in=[1, 2, 3]).order_by('-plan_start_date')[:20],
    }
    return render(request, 'production/scheduling/index.html', context)


def scheduling_optimize(request):
    """执行智能排程优化"""
    if request.method == 'POST':
        try:
            strategy = request.POST.get('strategy', 'hybrid')
            start_date = request.POST.get('start_date')
            end_date = request.POST.get('end_date')

            if start_date:
                start_date = datetime.strptime(start_date, '%Y-%m-%d')
            else:
                start_date = timezone.now().replace(hour=0, minute=0, second=0, microsecond=0)

            if end_date:
                end_date = datetime.strptime(end_date, '%Y-%m-%d')
            else:
                end_date = start_date + timedelta(days=30)

            service = SchedulingOptimizerService(user=request.user)
            result = service.optimize_schedule(
                start_date=start_date,
                end_date=end_date,
                strategy=strategy
            )

            return JsonResponse({
                'success': True,
                'message': result.message,
                'scheduled_count': len(result.scheduled_tasks),
                'unscheduled_count': len(result.unscheduled_tasks),
                'optimization_score': result.optimization_score,
                'execution_time': result.execution_time,
                'gantt_data': GanttChartService().generate_gantt_data(result.scheduled_tasks)
            })
        except Exception as e:
            logger.error(f"排程优化失败: {str(e)}")
            return JsonResponse({
                'success': False,
                'message': f'排程优化失败: {str(e)}'
            })

    return JsonResponse({'success': False, 'message': '仅支持POST请求'})


def scheduling_bottleneck_analysis(request):
    """瓶颈分析"""
    try:
        start_date = request.GET.get('start_date')
        end_date = request.GET.get('end_date')

        if start_date:
            start_date = datetime.strptime(start_date, '%Y-%m-%d').date()
        else:
            start_date = timezone.now().date()

        if end_date:
            end_date = datetime.strptime(end_date, '%Y-%m-%d').date()
        else:
            end_date = start_date + timedelta(days=30)

        service = SchedulingOptimizerService(user=request.user)
        analysis = service.calculate_bottleneck_analysis(start_date, end_date)

        return JsonResponse({
            'success': True,
            'analysis': analysis
        })
    except Exception as e:
        return JsonResponse({
            'success': False,
            'message': str(e)
        })


def scheduling_simulation(request, plan_id):
    """排程模拟"""
    try:
        plan = production_object_or_404(request.user, ProductionPlan, pk=plan_id)

        service = SchedulingOptimizerService(user=request.user)
        simulation = service.simulate_schedule(plan)

        return JsonResponse({
            'success': True,
            'simulation': simulation
        })
    except Exception as e:
        return JsonResponse({
            'success': False,
            'message': str(e)
        })


def gantt_chart_data(request):
    """获取甘特图数据"""
    try:
        service = SchedulingOptimizerService(user=request.user)

        start_date = request.GET.get('start_date')
        end_date = request.GET.get('end_date')

        if start_date:
            start_date = datetime.strptime(start_date, '%Y-%m-%d')
        else:
            start_date = timezone.now().replace(hour=0, minute=0, second=0, microsecond=0)

        if end_date:
            end_date = datetime.strptime(end_date, '%Y-%m-%d')
        else:
            end_date = start_date + timedelta(days=30)

        result = service.optimize_schedule(
            start_date=start_date,
            end_date=end_date,
            strategy='hybrid'
        )

        gantt_data = GanttChartService().generate_gantt_data(result.scheduled_tasks)

        return JsonResponse({
            'success': True,
            'gantt_data': gantt_data
        })
    except Exception as e:
        return JsonResponse({
            'success': False,
            'message': str(e)
        })


def delivery_prediction(request, plan_id=None):
    """交期达成率预测"""
    try:
        if plan_id:
            plan = production_object_or_404(request.user, ProductionPlan, pk=plan_id)
            service = DeliveryPredictionService()
            prediction = service.predict_delivery_rate(plan)
            return JsonResponse({'success': True, 'prediction': prediction})

        plans = production_plan_scope(request.user).filter(status__in=[2, 3])
        predictions = []
        service = DeliveryPredictionService()

        for plan in plans:
            prediction = service.predict_delivery_rate(plan)
            predictions.append(prediction)

        return JsonResponse({
            'success': True,
            'predictions': predictions
        })
    except Exception as e:
        return JsonResponse({
            'success': False,
            'message': str(e)
        })


def equipment_monitor_realtime(request):
    """实时设备监控页面"""
    context = _build_equipment_monitor_context(request.user)
    return render(request, 'production/monitor/index.html', context)


def equipment_status_api(request, equipment_id):
    """获取设备实时状态API"""
    try:
        service = EquipmentMonitorService(user=request.user)
        status = service.get_equipment_status(equipment_id)
        return JsonResponse({'success': True, 'status': status})
    except Exception as e:
        return JsonResponse({'success': False, 'message': str(e)})


def equipment_data_history(request, equipment_id):
    """获取设备历史数据"""
    try:
        service = EquipmentMonitorService(user=request.user)

        start_time = request.GET.get('start_time')
        end_time = request.GET.get('end_time')
        metric_name = request.GET.get('metric_name')
        limit = int(request.GET.get('limit', 500))

        if start_time:
            start_time = datetime.strptime(start_time, '%Y-%m-%dT%H:%M:%S')
        if end_time:
            end_time = datetime.strptime(end_time, '%Y-%m-%dT%H:%M:%S')

        history = service.get_equipment_data_history(
            equipment_id,
            start_time=start_time,
            end_time=end_time,
            metric_name=metric_name,
            limit=limit
        )

        return JsonResponse({'success': True, 'history': history})
    except Exception as e:
        return JsonResponse({'success': False, 'message': str(e)})


def equipment_oee(request, equipment_id):
    """获取设备OEE"""
    try:
        service = EquipmentMonitorService(user=request.user)

        start_date = request.GET.get('start_date')
        end_date = request.GET.get('end_date')

        if start_date:
            start_date = datetime.strptime(start_date, '%Y-%m-%d').date()
        if end_date:
            end_date = datetime.strptime(end_date, '%Y-%m-%d').date()

        oee = service.calculate_equipment_oee(
            equipment_id,
            start_date=start_date,
            end_date=end_date
        )

        return JsonResponse({'success': True, 'oee': oee})
    except Exception as e:
        return JsonResponse({'success': False, 'message': str(e)})


def production_progress(request, plan_id=None, task_id=None):
    """获取生产进度"""
    try:
        service = EquipmentMonitorService(user=request.user)
        progress = service.get_production_progress(
            plan_id=plan_id, task_id=task_id)
        return JsonResponse({'success': True, 'progress': progress})
    except Exception as e:
        return JsonResponse({'success': False, 'message': str(e)})


def alert_list(request):
    """告警列表页面"""
    return render(request, 'production/alert/list.html')


def alert_api(request):
    """获取告警API"""
    try:
        equipment_id = request.GET.get('equipment_id')
        severity = request.GET.get('severity', '').strip()
        time_range = request.GET.get('time_range', '').strip()

        service = AlertRuleService()
        alerts = service.get_all_alerts(limit=50)
        visible_equipment_ids = set(
            production_record_scope(request.user, Equipment).values_list('pk', flat=True)
        )
        alerts = [
            alert for alert in alerts
            if alert.get('equipment_id') in visible_equipment_ids
        ]

        if equipment_id:
            alerts = [a for a in alerts if a.get(
                'equipment_id') == int(equipment_id)]
        if severity:
            alerts = [a for a in alerts if a.get('severity') == severity]
        if time_range in {'today', 'week', 'month'}:
            now = timezone.now()
            if time_range == 'today':
                cutoff = now - timedelta(days=1)
            elif time_range == 'week':
                cutoff = now - timedelta(days=7)
            else:
                cutoff = now - timedelta(days=30)
            filtered_alerts = []
            for alert in alerts:
                timestamp = alert.get('timestamp')
                if not timestamp:
                    continue
                try:
                    alert_time = datetime.fromisoformat(timestamp)
                    if timezone.is_aware(cutoff) and timezone.is_naive(alert_time):
                        alert_time = timezone.make_aware(alert_time, timezone.get_current_timezone())
                    elif timezone.is_naive(cutoff) and timezone.is_aware(alert_time):
                        alert_time = timezone.make_naive(alert_time, timezone.get_current_timezone())
                except ValueError:
                    continue
                if alert_time >= cutoff:
                    filtered_alerts.append(alert)
            alerts = filtered_alerts

        return JsonResponse({'success': True, 'alerts': alerts})
    except Exception as e:
        return JsonResponse({'success': False, 'message': str(e)})


def alert_acknowledge(request, alert_id):
    """确认告警"""
    try:
        equipment_id = str(alert_id).split('_', 1)[0]
        if not equipment_id.isdigit() or not production_record_scope(
                request.user, Equipment).filter(pk=int(equipment_id)).exists():
            return JsonResponse({'success': False, 'message': '无权操作该告警'}, status=403)
        service = AlertRuleService()
        service.acknowledge_alert(alert_id, request.user.id)
        return JsonResponse({'success': True})
    except Exception as e:
        return JsonResponse({'success': False, 'message': str(e)})


def performance_analysis(request):
    """性能分析页面"""
    service = ProductionStatisticsService(user=request.user)

    start_date = request.GET.get('start_date')
    end_date = request.GET.get('end_date')

    if start_date:
        start_date = datetime.strptime(start_date, '%Y-%m-%d').date()
    else:
        start_date = timezone.now().date() - timedelta(days=30)

    if end_date:
        end_date = datetime.strptime(end_date, '%Y-%m-%d').date()
    else:
        end_date = timezone.now().date()

    summary = service.get_production_summary(start_date, end_date)
    equipment_stats = service.get_equipment_efficiency(start_date, end_date)

    context = {
        'summary': summary,
        'equipment_stats': equipment_stats,
        'start_date': start_date,
        'end_date': end_date
    }
    return render(request, 'production/analysis/index.html', context)


def statistics_production_summary(request):
    """生产统计概览API"""
    try:
        start_date = request.GET.get('start_date')
        end_date = request.GET.get('end_date')
        department_id = request.GET.get('department_id')

        if start_date:
            start_date = datetime.strptime(start_date, '%Y-%m-%d')
        if end_date:
            end_date = datetime.strptime(end_date, '%Y-%m-%d')

        service = ProductionStatisticsService(user=request.user)
        summary = service.get_production_summary(
            start_date=start_date,
            end_date=end_date,
            department_id=department_id
        )

        return JsonResponse({'success': True, 'summary': summary})
    except Exception as e:
        return JsonResponse({'success': False, 'message': str(e)})


def statistics_production_trend(request):
    """生产趋势API"""
    try:
        start_date = request.GET.get('start_date')
        end_date = request.GET.get('end_date')
        granularity = request.GET.get('granularity', 'day')

        if start_date:
            start_date = datetime.strptime(start_date, '%Y-%m-%d')
        if end_date:
            end_date = datetime.strptime(end_date, '%Y-%m-%d')

        service = ProductionStatisticsService(user=request.user)
        trend = service.get_production_trend(
            start_date=start_date,
            end_date=end_date,
            granularity=granularity
        )

        return JsonResponse({'success': True, 'trend': trend})
    except Exception as e:
        return JsonResponse({'success': False, 'message': str(e)})


def statistics_quality(request):
    """质量统计API"""
    try:
        start_date = request.GET.get('start_date')
        end_date = request.GET.get('end_date')

        if start_date:
            start_date = datetime.strptime(start_date, '%Y-%m-%d')
        if end_date:
            end_date = datetime.strptime(end_date, '%Y-%m-%d')

        service = ProductionStatisticsService(user=request.user)
        quality = service.get_quality_statistics(
            start_date=start_date,
            end_date=end_date
        )

        return JsonResponse({'success': True, 'quality': quality})
    except Exception as e:
        return JsonResponse({'success': False, 'message': str(e)})


def statistics_equipment_efficiency(request):
    """设备效率API"""
    try:
        start_date = request.GET.get('start_date')
        end_date = request.GET.get('end_date')

        if start_date:
            start_date = datetime.strptime(start_date, '%Y-%m-%d')
        if end_date:
            end_date = datetime.strptime(end_date, '%Y-%m-%d')

        service = ProductionStatisticsService(user=request.user)
        efficiency = service.get_equipment_efficiency(
            start_date=start_date,
            end_date=end_date
        )

        return JsonResponse({'success': True, 'efficiency': efficiency})
    except Exception as e:
        return JsonResponse({'success': False, 'message': str(e)})


def statistics_labor_efficiency(request):
    """人员效率API"""
    try:
        start_date = request.GET.get('start_date')
        end_date = request.GET.get('end_date')

        if start_date:
            start_date = datetime.strptime(start_date, '%Y-%m-%d')
        if end_date:
            end_date = datetime.strptime(end_date, '%Y-%m-%d')

        service = ProductionStatisticsService(user=request.user)
        efficiency = service.get_labor_efficiency(
            start_date=start_date,
            end_date=end_date
        )

        return JsonResponse({'success': True, 'efficiency': efficiency})
    except Exception as e:
        return JsonResponse({'success': False, 'message': str(e)})


def statistics_cost(request):
    """成本分析API"""
    try:
        start_date = request.GET.get('start_date')
        end_date = request.GET.get('end_date')

        if start_date:
            start_date = datetime.strptime(start_date, '%Y-%m-%d')
        if end_date:
            end_date = datetime.strptime(end_date, '%Y-%m-%d')

        service = ProductionStatisticsService(user=request.user)
        cost = service.get_cost_analysis(
            start_date=start_date,
            end_date=end_date
        )

        return JsonResponse({'success': True, 'cost': cost})
    except Exception as e:
        return JsonResponse({'success': False, 'message': str(e)})


def statistics_on_time_delivery(request):
    """准时交货率API"""
    try:
        start_date = request.GET.get('start_date')
        end_date = request.GET.get('end_date')

        if start_date:
            start_date = datetime.strptime(start_date, '%Y-%m-%d')
        if end_date:
            end_date = datetime.strptime(end_date, '%Y-%m-%d')

        service = ProductionStatisticsService(user=request.user)
        delivery = service.get_on_time_delivery_rate(
            start_date=start_date,
            end_date=end_date
        )

        return JsonResponse({'success': True, 'delivery': delivery})
    except Exception as e:
        return JsonResponse({'success': False, 'message': str(e)})


def statistics_comprehensive_report(request):
    """综合分析报告API"""
    try:
        start_date = request.GET.get('start_date')
        end_date = request.GET.get('end_date')

        if start_date:
            start_date = datetime.strptime(start_date, '%Y-%m-%d')
        if end_date:
            end_date = datetime.strptime(end_date, '%Y-%m-%d')

        service = ProductionStatisticsService(user=request.user)
        report = service.generate_comprehensive_report(
            start_date=start_date,
            end_date=end_date
        )

        return JsonResponse({'success': True, 'report': report})
    except Exception as e:
        return JsonResponse({'success': False, 'message': str(e)})
