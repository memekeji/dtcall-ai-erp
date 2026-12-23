"""Production plans, production tasks and quality check views."""
from django.shortcuts import render, redirect
from django.db.models import Q, Avg, Count, Sum, Max
from django.utils import timezone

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
    ProductionTask,
    QualityCheck,
    MaterialRequest,
    WorkCompletionReport,
    ProductReceipt,
    OrderMaterialConfirmation,
)
from ..forms import (
    ProductionPlanForm,
    ProductionTaskForm,
    QualityCheckForm,
)

from ._shared import (
    _delete_model_object,
    _get_paginated_queryset,
    _render_model_form,
    _saved_feedback,
)


def production_task_index(request):
    """生产管理首页"""
    plans = production_plan_scope(request.user)
    tasks = production_task_scope(request.user)
    equipments_scope = production_record_scope(request.user, Equipment)
    recent_plans = plans.select_related('product').order_by('-create_time')[:5]
    recent_tasks = tasks.select_related('plan', 'procedure').order_by('-create_time')[:5]
    equipments = equipments_scope.order_by('-status')[:5]
    equipment_total = equipments_scope.count()
    active_equipment_count = equipments_scope.filter(status=1).count()
    equipment_utilization = round((active_equipment_count / equipment_total) * 100, 2) if equipment_total else 0
    avg_completion = tasks.exclude(status=5).aggregate(avg_rate=Avg('completed_quantity'))['avg_rate'] or 0
    task_total = tasks.count()
    production_efficiency = round((tasks.filter(status=3).count() / task_total) * 100, 2) if task_total else 0

    context = {
        'plan_count': plans.count(),
        'task_count': task_total,
        'completed_task_count': tasks.filter(status=3).count(),
        'active_task_count': tasks.filter(status=2).count(),
        'active_plan_count': plans.filter(status=3).count(),
        'equipment_utilization': equipment_utilization,
        'production_efficiency': production_efficiency,
        'avg_completion': round(avg_completion, 2) if avg_completion else 0,
        'recent_plans': recent_plans,
        'recent_tasks': recent_tasks,
        'equipments': equipments,
        'material_request_count': production_record_scope(request.user, MaterialRequest).count(),
        'completion_report_count': production_record_scope(request.user, WorkCompletionReport).count(),
        'receipt_count': production_record_scope(request.user, ProductReceipt).count(),
        'maintenance_due_count': equipments_scope.filter(
            next_maintenance__isnull=False,
            next_maintenance__lte=timezone.now().date(),
        ).count(),
    }
    return render(request, 'production/task/index.html', context)


def production_plan_list(request):
    """计划列表"""
    plans = production_plan_scope(request.user).select_related(
        'product',
        'bom',
        'procedure_set',
        'process_route',
        'department',
        'manager').all()
    status = request.GET.get('status', '').strip()
    if status:
        plans = plans.filter(status=status)
    page_obj, context = _get_paginated_queryset(
        request, plans,
        search_fields=['name', 'code'],
        default_order='-create_time'
    )
    context['model_name'] = '生产计划'
    context['status'] = status
    context['status_choices'] = ProductionPlan.STATUS_CHOICES
    return render(request, 'production/plan/list.html', context)


def production_plan_add(request):
    """添加计划"""
    return _render_model_form(
        request,
        ProductionPlanForm,
        'production/plan/form.html',
        'production:production_plan_list',
        '生产计划'
    )


def production_plan_edit(request, pk):
    """编辑计划"""
    return _render_model_form(
        request,
        ProductionPlanForm,
        'production/plan/form.html',
        'production:production_plan_list',
        '生产计划',
        model_class=ProductionPlan,
        pk=pk
    )


def production_plan_delete(request, pk):
    """删除计划"""
    return _delete_model_object(
        request, ProductionPlan, pk, 'production:production_plan_list', '生产计划')


def production_plan_detail(request, pk):
    """计划详情"""
    plan = production_object_or_404(request.user,
        production_plan_scope(request.user).select_related('product', 'bom', 'procedure_set', 'process_route', 'department', 'manager'),
        pk=pk,
    )
    tasks = plan.tasks.select_related('procedure', 'equipment', 'assignee').all()
    day_plans = plan.day_plans.all()[:5]
    completion_reports = WorkCompletionReport.objects.filter(
        production_task__plan=plan
    ).select_related('production_task').order_by('-create_time')[:5]
    return render(request, 'production/plan/detail.html',
                  {
                      'plan': plan,
                      'tasks': tasks,
                      'day_plans': day_plans,
                      'completion_reports': completion_reports,
                      'material_request_count': plan.material_requests.count(),
                      'material_issue_count': plan.material_issues.count(),
                      'material_return_count': plan.material_returns.count(),
                      'material_scrap_count': plan.material_scraps.count(),
                      'product_receipt_count': plan.product_receipts.count(),
                  })


def production_task_list(request):
    """任务列表"""
    tasks = production_task_scope(request.user).select_related(
        'plan__product', 'procedure', 'equipment', 'assignee', 'creator'
    ).all()
    status = request.GET.get('status', '').strip()
    assignee = request.GET.get('assignee', '').strip()
    equipment = request.GET.get('equipment', '').strip()
    if status:
        tasks = tasks.filter(status=status)
    if assignee:
        tasks = tasks.filter(assignee_id=assignee)
    if equipment:
        tasks = tasks.filter(equipment_id=equipment)
    page_obj, context = _get_paginated_queryset(
        request, tasks,
        search_fields=['name', 'code', 'plan__name', 'plan__code', 'procedure__name', 'equipment__name', 'equipment__code', 'assignee__username'],
        default_order='-create_time'
    )
    context['model_name'] = '生产任务'
    context['status'] = status
    context['assignee'] = assignee
    context['equipment'] = equipment
    context['status_choices'] = ProductionTask.STATUS_CHOICES
    context['assignees'] = filter_employees_by_department(
        Admin.objects.filter(is_active=True, status=1), request.user,
    ).order_by('username') | Admin.objects.filter(pk=request.user.pk)
    context['equipments'] = Equipment.objects.order_by('name')
    return render(request, 'production/task_execution/list.html', context)


def production_task_add(request):
    """添加任务"""
    return _render_model_form(
        request,
        ProductionTaskForm,
        'production/task_execution/form.html',
        'production:production_task_list',
        '生产任务'
    )


def production_task_edit(request, pk):
    """编辑任务"""
    return _render_model_form(
        request,
        ProductionTaskForm,
        'production/task_execution/form.html',
        'production:production_task_list',
        '生产任务',
        model_class=ProductionTask,
        pk=pk
    )


def production_task_delete(request, pk):
    """删除任务"""
    return _delete_model_object(
        request, ProductionTask, pk, 'production:production_task_list', '生产任务')


def production_task_detail(request, pk):
    """任务详情"""
    task = production_object_or_404(request.user,
        production_task_scope(request.user).select_related('plan', 'procedure', 'equipment', 'assignee', 'creator', 'suspended_by'),
        pk=pk,
    )
    quality_checks = task.quality_checks.all()
    data_collections = task.data_collections.all()
    completion_reports = task.completion_reports.select_related('approved_by', 'created_by').all()
    resource_consumptions = task.resource_consumptions.all()
    material_confirmations = OrderMaterialConfirmation.objects.filter(
        material_issue__production_plan=task.plan
    ).select_related('material_issue').order_by('-confirm_time')[:5]
    return render(request, 'production/task_execution/detail.html', {
        'task': task,
        'quality_checks': quality_checks,
        'data_collections': data_collections,
        'completion_reports': completion_reports,
        'resource_consumptions': resource_consumptions,
        'material_confirmations': material_confirmations,
    })


def production_task_start(request, pk):
    """开始任务"""
    task = production_object_or_404(request.user, production_task_scope(request.user, write=True), pk=pk)
    task.status = 2
    task.actual_start_time = timezone.now()
    task.save()
    _saved_feedback(request, '任务已开始')
    return redirect('production:production_task_detail', pk=pk)


def production_task_complete(request, pk):
    """完成任务"""
    task = production_object_or_404(request.user, production_task_scope(request.user, write=True), pk=pk)
    task.status = 3
    task.actual_end_time = timezone.now()
    task.completed_quantity = task.quantity
    task.qualified_quantity = task.quantity
    task.save()
    task.plan.check_auto_complete()
    _saved_feedback(request, '任务已完成')
    return redirect('production:production_task_detail', pk=pk)


def production_task_quality(request, pk):
    """任务质量检查"""
    task = production_object_or_404(request.user, production_task_scope(request.user, write=True), pk=pk)
    if request.method == 'POST':
        form = QualityCheckForm(request.POST)
        if form.is_valid():
            check = form.save(commit=False)
            check.task = task
            check.save()
            task.qualified_quantity = check.qualified_quantity
            task.defective_quantity = check.defective_quantity
            task.completed_quantity = check.check_quantity
            task.save()
            task.update_task_status()
            _saved_feedback(request, '质量检查已记录')
            return redirect('production:production_task_detail', pk=pk)
    else:
        form = QualityCheckForm(initial={'task': task})
    return render(request, 'production/quality/form.html',
                  {'form': form, 'task': task, 'action': '添加'})


def production_task_suspend(request, pk):
    """挂起任务"""
    task = production_object_or_404(request.user, production_task_scope(request.user, write=True), pk=pk)
    task.status = 6
    task.suspended_by = request.user
    task.suspended_time = timezone.now()
    task.suspend_reason = request.POST.get('reason', '')
    task.save()
    _saved_feedback(request, '任务已挂起')
    return redirect('production:production_task_detail', pk=pk)


def production_task_resume(request, pk):
    """恢复任务"""
    task = production_object_or_404(request.user, production_task_scope(request.user, write=True), pk=pk)
    task.status = 2
    task.suspended_by = None
    task.suspended_time = None
    task.suspend_reason = ''
    task.save()
    _saved_feedback(request, '任务已恢复')
    return redirect('production:production_task_detail', pk=pk)


def quality_check_list(request):
    """检查列表"""
    checks = production_record_scope(request.user, QualityCheck).select_related(
        'task', 'task__plan', 'task__procedure', 'created_by'
    ).all()
    selected_task = request.GET.get('task', '').strip()
    selected_result = request.GET.get('result', '').strip()
    if selected_task:
        checks = checks.filter(task_id=selected_task)
    if selected_result:
        checks = checks.filter(result=selected_result)
    page_obj, context = _get_paginated_queryset(
        request, checks,
        search_fields=['task__name', 'task__code', 'defect_description', 'improvement_suggestion'],
        default_order='-check_time'
    )
    summary = checks.aggregate(
        total=Count('id'),
        total_checked=Sum('check_quantity'),
        total_qualified=Sum('qualified_quantity'),
        pending_count=Count('id', filter=Q(result=3)),
        unqualified_count=Count('id', filter=Q(result=2)),
        latest_check_time=Max('check_time'),
    )
    total_checked = summary.get('total_checked') or 0
    total_qualified = summary.get('total_qualified') or 0
    avg_qualified_rate = round((float(total_qualified) / float(total_checked)) * 100, 2) if total_checked else 0
    context.update({
        'tasks': production_task_scope(request.user).select_related('plan').order_by('name'),
        'result_choices': QualityCheck.STATUS_CHOICES,
        'selected_task': selected_task,
        'selected_result': selected_result,
        'summary': summary,
        'avg_qualified_rate': avg_qualified_rate,
    })
    return render(request, 'production/quality/list.html', context)


def quality_check_add(request):
    """添加检查"""
    return _render_model_form(
        request,
        QualityCheckForm,
        'production/quality/form.html',
        'production:quality_check_list',
        '质量检查'
    )


def quality_check_edit(request, pk):
    """编辑检查"""
    return _render_model_form(
        request,
        QualityCheckForm,
        'production/quality/form.html',
        'production:quality_check_list',
        '质量检查',
        model_class=QualityCheck,
        pk=pk
    )


def quality_check_delete(request, pk):
    """删除检查"""
    return _delete_model_object(
        request, QualityCheck, pk, 'production:quality_check_list', '质量检查')


def quality_check_detail(request, pk):
    """检查详情"""
    check = production_object_or_404(
        request.user,
        QualityCheck.objects.select_related('task', 'task__plan', 'task__procedure', 'created_by'),
        pk=pk,
    )
    return render(request, 'production/quality/detail.html', {'check': check})
