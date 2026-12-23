"""Order changes, day plans, material request/issue/return/scrap views."""
from django.shortcuts import render, redirect
from django.views.decorators.http import require_POST
from django.db import transaction
from django.utils import timezone
from django.contrib import messages

from ..access import (
    production_object_or_404,
    production_plan_scope,
    production_record_scope,
)
from ..models import (
    ProductionOrderChange,
    ProductionLineDayPlan,
    MaterialRequest,
    MaterialIssue,
    MaterialReturn,
    MaterialScrap,
    ProductReceipt,
)
from ..forms import (
    ProductionOrderChangeForm,
    ProductionLineDayPlanForm,
    MaterialRequestForm,
    MaterialIssueForm,
    MaterialReturnForm,
    MaterialScrapForm,
)
from ..services.material_flow_service import MaterialFlowError, MaterialFlowService

from ._shared import (
    _apply_order_change,
    _ensure_day_plan_defaults,
    _get_paginated_queryset,
    _initialize_form_with_query_data,
    _posted_inventory_document,
    _saved_feedback,
    _style_production_form,
)


def production_order_change_list(request):
    """生产订单变更列表"""
    changes = ProductionOrderChange.objects.select_related(
        'production_plan',
        'creator'
    ).all()
    change_type = request.GET.get('change_type', '').strip()
    if change_type:
        changes = changes.filter(change_type=change_type)
    page_obj, context = _get_paginated_queryset(
        request, changes,
        search_fields=['change_type', 'change_reason'],
        default_order='-create_time'
    )
    context['change_type'] = change_type
    return render(request, 'production/order_change/list.html', context)


def production_order_change_add(request):
    """添加生产订单变更"""
    if request.method == 'POST':
        form = ProductionOrderChangeForm(request.POST)
        _style_production_form(form)
        if form.is_valid():
            change = form.save(commit=False)
            change.creator = request.user
            change.save()
            _saved_feedback(request, '生产订单变更添加成功')
            return redirect('production:production_order_change_list')
    else:
        form = ProductionOrderChangeForm()
        _initialize_form_with_query_data(form, request, {'production_plan': 'plan'})
        _style_production_form(form)
    return render(request, 'production/order_change/form.html',
                  {'form': form, 'action': '添加'})


def production_order_change_edit(request, pk):
    """编辑生产订单变更"""
    change = production_object_or_404(request.user, ProductionOrderChange, pk=pk)
    if request.method == 'POST':
        form = ProductionOrderChangeForm(request.POST, instance=change)
        _style_production_form(form)
        if form.is_valid():
            form.save()
            _saved_feedback(request, '生产订单变更编辑成功')
            return redirect('production:production_order_change_list')
    else:
        form = ProductionOrderChangeForm(instance=change)
        _style_production_form(form)
    return render(request, 'production/order_change/form.html',
                  {'form': form, 'action': '编辑'})


def production_order_change_approve(request, pk):
    """审核生产订单变更"""
    change = production_object_or_404(request.user, ProductionOrderChange, pk=pk)
    change.status = 2
    change.approved_by = request.user
    change.approved_time = timezone.now()
    change.save()
    _saved_feedback(request, '变更已审核')
    return redirect('production:production_order_change_list')


def production_order_change_execute(request, pk):
    """执行生产订单变更"""
    change = production_object_or_404(request.user, ProductionOrderChange, pk=pk)
    if change.status == 2:
        try:
            with transaction.atomic():
                _apply_order_change(change)
            _saved_feedback(request, '变更已执行并同步到关联生产对象')
        except Exception as exc:
            messages.error(request, f'变更执行失败：{exc}')
    else:
        messages.error(request, '变更未审核，不能执行')
    return redirect('production:production_order_change_list')


def production_line_day_plan_list(request):
    """生产线日计划列表"""
    plans = ProductionLineDayPlan.objects.all()
    page_obj, context = _get_paginated_queryset(
        request, plans,
        search_fields=['name', 'code'],
        default_order='-plan_date'
    )
    return render(request, 'production/line_day_plan/list.html', context)


def production_line_day_plan_add(request):
    """添加生产线日计划"""
    if request.method == 'POST':
        form = ProductionLineDayPlanForm(request.POST)
        _style_production_form(form)
        if form.is_valid():
            day_plan = form.save(commit=False)
            _ensure_day_plan_defaults(day_plan, request.user)
            day_plan.save()
            _saved_feedback(request, '生产线日计划添加成功')
            return redirect('production:production_line_day_plan_list')
    else:
        form = ProductionLineDayPlanForm()
        _initialize_form_with_query_data(form, request, {'production_plan': 'plan'})
        _style_production_form(form)
    return render(request, 'production/line_day_plan/form.html',
                  {'form': form, 'action': '添加'})


def production_line_day_plan_edit(request, pk):
    """编辑生产线日计划"""
    plan = production_object_or_404(request.user, ProductionLineDayPlan, pk=pk)
    if request.method == 'POST':
        form = ProductionLineDayPlanForm(request.POST, instance=plan)
        _style_production_form(form)
        if form.is_valid():
            day_plan = form.save(commit=False)
            _ensure_day_plan_defaults(day_plan, request.user)
            day_plan.save()
            _saved_feedback(request, '生产线日计划编辑成功')
            return redirect('production:production_line_day_plan_list')
    else:
        form = ProductionLineDayPlanForm(instance=plan)
        _style_production_form(form)
    return render(request, 'production/line_day_plan/form.html',
                  {'form': form, 'action': '编辑'})


def production_line_day_plan_delete(request, pk):
    """删除生产线日计划"""
    plan = production_object_or_404(request.user, ProductionLineDayPlan, pk=pk)
    plan.delete()
    _saved_feedback(request, '生产线日计划删除成功')
    return redirect('production:production_line_day_plan_list')


def material_management_dashboard(request):
    """生产物料管理看板"""
    visible_requests = production_record_scope(request.user, MaterialRequest)
    visible_issues = production_record_scope(request.user, MaterialIssue)
    visible_returns = production_record_scope(request.user, MaterialReturn)
    visible_scraps = production_record_scope(request.user, MaterialScrap)
    visible_receipts = production_record_scope(request.user, ProductReceipt)
    pending_requests = visible_requests.filter(status=1).count()
    pending_issues = visible_issues.filter(status__in=[1, 2]).count()
    pending_returns = visible_returns.filter(status__in=[1, 2]).count()
    pending_scraps = visible_scraps.filter(status__in=[1, 2]).count()
    pending_receipts = visible_receipts.filter(status__in=[1, 2]).count()

    low_stock_items = []
    active_plans = production_plan_scope(request.user).select_related(
        'bom', 'product').filter(status__in=[1, 2, 3])[:6]
    for plan in active_plans:
        if not plan.bom_id:
            continue
        for snapshot in MaterialFlowService.build_bom_inventory_snapshot(plan.bom):
            available = snapshot['available_quantity']
            demand = snapshot['item'].quantity * plan.quantity
            if available < demand:
                low_stock_items.append({
                    'plan': plan,
                    'bom_item': snapshot['item'],
                    'inventory_item': snapshot['inventory_item'],
                    'available_quantity': available,
                    'required_quantity': demand,
                    'shortage_quantity': demand - available,
                })
    low_stock_items = low_stock_items[:8]

    context = {
        'pending_requests': pending_requests,
        'pending_issues': pending_issues,
        'pending_returns': pending_returns,
        'pending_scraps': pending_scraps,
        'pending_receipts': pending_receipts,
        'recent_requests': visible_requests.select_related('production_plan', 'created_by').order_by('-create_time')[:5],
        'recent_issues': visible_issues.select_related('production_plan', 'created_by').order_by('-create_time')[:5],
        'recent_returns': visible_returns.select_related('production_plan', 'created_by').order_by('-create_time')[:5],
        'recent_scraps': visible_scraps.select_related('production_plan', 'created_by').order_by('-create_time')[:5],
        'recent_receipts': visible_receipts.select_related('production_plan', 'created_by').order_by('-create_time')[:5],
        'low_stock_items': low_stock_items,
    }
    return render(request, 'production/material/dashboard.html', context)


def material_request_list(request):
    """领料申请列表"""
    requests = MaterialRequest.objects.select_related(
        'production_plan', 'production_task', 'created_by', 'approved_by'
    ).all()
    page_obj, context = _get_paginated_queryset(
        request, requests,
        search_fields=['code'],
        default_order='-create_time'
    )
    return render(request, 'production/material_request/list.html', context)


def material_request_add(request):
    """添加领料申请"""
    if request.method == 'POST':
        form = MaterialRequestForm(request.POST)
        _style_production_form(form)
        if form.is_valid():
            material_request = form.save(commit=False)
            material_request.created_by = request.user
            MaterialFlowService.ensure_document_code(material_request, 'REQ')
            material_request.save()
            MaterialFlowService.ensure_material_request_items(material_request)
            _saved_feedback(request, '领料申请添加成功')
            return redirect('production:material_request_list')
    else:
        form = MaterialRequestForm()
        _initialize_form_with_query_data(form, request, {'production_plan': 'plan', 'production_task': 'task'})
        _style_production_form(form)
    production_plans = production_plan_scope(request.user).filter(
        status__in=[1, 2]).order_by('-create_time')
    return render(request, 'production/material_request/form.html', {
        'form': form,
        'action': '添加',
        'production_plans': production_plans
    })


def material_request_edit(request, pk):
    """编辑领料申请"""
    material_request = production_object_or_404(request.user, MaterialRequest, pk=pk)
    if request.method == 'POST':
        form = MaterialRequestForm(request.POST, instance=material_request)
        _style_production_form(form)
        if form.is_valid():
            material_request = form.save()
            MaterialFlowService.ensure_material_request_items(material_request)
            _saved_feedback(request, '领料申请编辑成功')
            return redirect('production:material_request_list')
    else:
        form = MaterialRequestForm(instance=material_request)
        _style_production_form(form)
    production_plans = production_plan_scope(request.user).filter(
        status__in=[1, 2]).order_by('-create_time')
    return render(request, 'production/material_request/form.html', {
        'form': form,
        'action': '编辑',
        'production_plans': production_plans
    })


def material_request_detail(request, pk):
    """领料申请详情"""
    material_request = production_object_or_404(request.user,
        MaterialRequest.objects.select_related('production_plan', 'production_task', 'created_by', 'approved_by'),
        pk=pk)
    MaterialFlowService.ensure_material_request_items(material_request)
    item_rows = []
    for item in material_request.items.select_related('bom_item'):
        summary = MaterialFlowService.get_inventory_summary(item.material_code, item.material_name)
        item_rows.append({
            'item': item,
            'inventory_item': summary['inventory_item'],
            'available_quantity': summary['available_quantity'],
            'total_quantity': summary['total_quantity'],
        })
    return render(request, 'production/material_request/detail.html', {
        'material_request': material_request,
        'item_rows': item_rows,
    })


def material_request_approve(request, pk):
    """审核领料申请"""
    material_request = production_object_or_404(request.user, MaterialRequest, pk=pk)
    MaterialFlowService.ensure_material_request_items(material_request)
    material_request.status = 2
    material_request.approved_by = request.user
    material_request.save()
    _saved_feedback(request, '领料申请已审核')
    return redirect('production:material_request_list')


def material_request_cancel(request, pk):
    """取消领料申请"""
    material_request = production_object_or_404(request.user, MaterialRequest, pk=pk)
    material_request.status = 5
    material_request.save()
    _saved_feedback(request, '领料申请已取消')
    return redirect('production:material_request_list')


def material_issue_list(request):
    """材料出库列表"""
    issues = MaterialIssue.objects.select_related(
        'material_request', 'production_plan', 'created_by', 'approved_by'
    ).all()
    page_obj, context = _get_paginated_queryset(
        request, issues,
        search_fields=['code'],
        default_order='-create_time'
    )
    return render(request, 'production/material_issue/list.html', context)


def material_issue_add(request):
    """添加材料出库"""
    if request.method == 'POST':
        form = MaterialIssueForm(request.POST)
        _style_production_form(form)
        if form.is_valid():
            issue = form.save(commit=False)
            issue.created_by = request.user
            MaterialFlowService.ensure_document_code(issue, 'ISS')
            issue.save()
            MaterialFlowService.ensure_material_issue_items(issue)
            _saved_feedback(request, '材料出库添加成功')
            return redirect('production:material_issue_list')
    else:
        form = MaterialIssueForm()
        _initialize_form_with_query_data(form, request, {'production_plan': 'plan', 'material_request': 'request'})
        _style_production_form(form)
    production_plans = production_plan_scope(request.user).filter(
        status__in=[1, 2]).order_by('-create_time')
    material_requests = list(
        production_record_scope(request.user, MaterialRequest).filter(
            status=2).values(
            'pk', 'code').order_by('-create_time'))
    return render(request, 'production/material_issue/form.html', {
        'form': form,
        'action': '添加',
        'production_plans': production_plans,
        'material_requests': material_requests
    })


@transaction.atomic
def material_issue_edit(request, pk):
    """编辑材料出库"""
    issue = production_object_or_404(request.user, MaterialIssue.objects.select_for_update(), pk=pk)
    if issue.status != 1:
        messages.error(request, '当前单据状态不允许该操作')
        return redirect('production:material_issue_list')
    if request.method == 'POST':
        form = MaterialIssueForm(request.POST, instance=issue)
        _style_production_form(form)
        if form.is_valid():
            issue = form.save()
            MaterialFlowService.ensure_material_issue_items(issue)
            _saved_feedback(request, '材料出库编辑成功')
            return redirect('production:material_issue_list')
    else:
        form = MaterialIssueForm(instance=issue)
        _style_production_form(form)
    production_plans = production_plan_scope(request.user).filter(
        status__in=[1, 2]).order_by('-create_time')
    material_requests = production_record_scope(request.user, MaterialRequest).filter(
        status=2).order_by('-create_time')
    return render(request, 'production/material_issue/form.html', {
        'form': form,
        'action': '编辑',
        'production_plans': production_plans,
        'material_requests': material_requests
    })



def material_issue_detail(request, pk):
    """材料出库详情"""
    issue = production_object_or_404(request.user,
        MaterialIssue.objects.select_related('material_request', 'production_plan', 'created_by', 'approved_by'),
        pk=pk)
    item_rows = []
    for item in issue.items.select_related('material_request_item'):
        summary = MaterialFlowService.get_inventory_summary(item.material_code, item.material_name)
        item_rows.append({
            'item': item,
            'inventory_item': summary['inventory_item'],
            'available_quantity': summary['available_quantity'],
            'total_quantity': summary['total_quantity'],
        })
    return render(request, 'production/material_issue/detail.html', {
        'issue': issue,
        'inventory_document': _posted_inventory_document(request, issue),
        'item_rows': item_rows,
    })


@require_POST
@transaction.atomic
def material_issue_approve(request, pk):
    """审核材料出库"""
    issue = production_object_or_404(request.user, MaterialIssue.objects.select_for_update(), pk=pk)
    if issue.status != 1:
        messages.error(request, '当前单据状态不允许该操作')
        return redirect('production:material_issue_list')
    MaterialFlowService.ensure_material_issue_items(issue)
    issue.status = 2
    issue.approved_by = request.user
    issue.save()
    _saved_feedback(request, '材料出库已审核')
    return redirect('production:material_issue_list')


@require_POST
def material_issue_execute(request, pk):
    """执行材料出库"""
    issue = production_object_or_404(request.user, MaterialIssue, pk=pk)
    try:
        MaterialFlowService.execute_material_issue(issue, request.user)
        _saved_feedback(request, '材料出库已执行并同步库存')
    except MaterialFlowError as exc:
        messages.error(request, str(exc))
    return redirect('production:material_issue_list')


@require_POST
@transaction.atomic
def material_issue_cancel(request, pk):
    """取消材料出库"""
    issue = production_object_or_404(request.user, MaterialIssue.objects.select_for_update(), pk=pk)
    if issue.status not in (1, 2):
        messages.error(request, '当前单据状态不允许该操作')
        return redirect('production:material_issue_list')
    issue.status = 4
    issue.save()
    _saved_feedback(request, '材料出库已取消')
    return redirect('production:material_issue_list')


def material_return_list(request):
    """退料列表"""
    returns = MaterialReturn.objects.select_related(
        'material_issue', 'production_plan', 'created_by', 'approved_by'
    ).all()
    page_obj, context = _get_paginated_queryset(
        request, returns,
        search_fields=['code'],
        default_order='-create_time'
    )
    return render(request, 'production/material_return/list.html', context)


def material_return_add(request):
    """添加退料"""
    if request.method == 'POST':
        form = MaterialReturnForm(request.POST)
        _style_production_form(form)
        if form.is_valid():
            material_return = form.save(commit=False)
            material_return.created_by = request.user
            MaterialFlowService.ensure_document_code(material_return, 'RET')
            material_return.save()
            MaterialFlowService.ensure_material_return_items(material_return)
            _saved_feedback(request, '退料添加成功')
            return redirect('production:material_return_list')
    else:
        form = MaterialReturnForm()
        _initialize_form_with_query_data(form, request, {'production_plan': 'plan', 'material_issue': 'issue'})
        _style_production_form(form)
    production_plans = production_plan_scope(request.user).filter(
        status__in=[1, 2]).order_by('-create_time')
    material_issues = list(
        production_record_scope(request.user, MaterialIssue).filter(
            status=3).values(
            'pk',
            'code').order_by('-create_time'))
    return render(request, 'production/material_return/form.html', {
        'form': form,
        'action': '添加',
        'production_plans': production_plans,
        'material_issues': material_issues
    })


@transaction.atomic
def material_return_edit(request, pk):
    """编辑退料"""
    material_return = production_object_or_404(request.user, MaterialReturn.objects.select_for_update(), pk=pk)
    if material_return.status != 1:
        messages.error(request, '当前单据状态不允许该操作')
        return redirect('production:material_return_list')
    if request.method == 'POST':
        form = MaterialReturnForm(request.POST, instance=material_return)
        _style_production_form(form)
        if form.is_valid():
            material_return = form.save()
            MaterialFlowService.ensure_material_return_items(material_return)
            _saved_feedback(request, '退料编辑成功')
            return redirect('production:material_return_list')
    else:
        form = MaterialReturnForm(instance=material_return)
        _style_production_form(form)
    production_plans = production_plan_scope(request.user).filter(
        status__in=[1, 2]).order_by('-create_time')
    material_issues = production_record_scope(request.user, MaterialIssue).filter(
        status=3).order_by('-create_time')
    return render(request, 'production/material_return/form.html', {
        'form': form,
        'action': '编辑',
        'production_plans': production_plans,
        'material_issues': material_issues
    })


def material_return_detail(request, pk):
    """退料详情"""
    material_return = production_object_or_404(request.user,
        MaterialReturn.objects.select_related('material_issue', 'production_plan', 'created_by', 'approved_by'),
        pk=pk)
    item_rows = list(material_return.items.select_related('material_issue_item'))
    return render(request, 'production/material_return/detail.html', {
        'material_return': material_return,
        'inventory_document': _posted_inventory_document(request, material_return, inbound=True),
        'item_rows': item_rows,
    })


@require_POST
@transaction.atomic
def material_return_approve(request, pk):
    """审核退料"""
    material_return = production_object_or_404(request.user, MaterialReturn.objects.select_for_update(), pk=pk)
    if material_return.status != 1:
        messages.error(request, '当前单据状态不允许该操作')
        return redirect('production:material_return_list')
    MaterialFlowService.ensure_material_return_items(material_return)
    material_return.status = 2
    material_return.approved_by = request.user
    material_return.save()
    _saved_feedback(request, '退料已审核')
    return redirect('production:material_return_list')


@require_POST
def material_return_execute(request, pk):
    """执行退料入库"""
    material_return = production_object_or_404(request.user, MaterialReturn, pk=pk)
    try:
        MaterialFlowService.execute_material_return(material_return, request.user)
        _saved_feedback(request, '退料已执行并同步库存')
    except MaterialFlowError as exc:
        messages.error(request, str(exc))
    return redirect('production:material_return_list')


@require_POST
@transaction.atomic
def material_return_cancel(request, pk):
    """取消退料"""
    material_return = production_object_or_404(request.user, MaterialReturn.objects.select_for_update(), pk=pk)
    if material_return.status not in (1, 2):
        messages.error(request, '当前单据状态不允许该操作')
        return redirect('production:material_return_list')
    material_return.status = 4
    material_return.save()
    _saved_feedback(request, '退料已取消')
    return redirect('production:material_return_list')


def material_scrap_list(request):
    """物料报废列表"""
    scraps = MaterialScrap.objects.select_related(
        'material_issue', 'production_plan', 'created_by', 'approved_by'
    ).all()
    page_obj, context = _get_paginated_queryset(
        request, scraps,
        search_fields=['code', 'scrap_reason'],
        default_order='-create_time'
    )
    return render(request, 'production/material_scrap/list.html', context)


def material_scrap_add(request):
    """添加物料报废"""
    if request.method == 'POST':
        form = MaterialScrapForm(request.POST)
        _style_production_form(form)
        if form.is_valid():
            material_scrap = form.save(commit=False)
            material_scrap.created_by = request.user
            MaterialFlowService.ensure_document_code(material_scrap, 'SCR')
            material_scrap.save()
            MaterialFlowService.ensure_material_scrap_items(material_scrap)
            _saved_feedback(request, '物料报废添加成功')
            return redirect('production:material_scrap_list')
    else:
        form = MaterialScrapForm()
        _initialize_form_with_query_data(form, request, {'production_plan': 'plan', 'material_issue': 'issue'})
        _style_production_form(form)
    production_plans = production_plan_scope(request.user).filter(
        status__in=[1, 2, 3]).order_by('-create_time')
    material_issues = production_record_scope(request.user, MaterialIssue).filter(
        status=3).order_by('-create_time')
    return render(request, 'production/material_scrap/form.html', {
        'form': form,
        'action': '添加',
        'production_plans': production_plans,
        'material_issues': material_issues
    })


@transaction.atomic
def material_scrap_edit(request, pk):
    """编辑物料报废"""
    material_scrap = production_object_or_404(request.user, MaterialScrap.objects.select_for_update(), pk=pk)
    if material_scrap.status != 1:
        messages.error(request, '当前单据状态不允许该操作')
        return redirect('production:material_scrap_list')
    if request.method == 'POST':
        form = MaterialScrapForm(request.POST, instance=material_scrap)
        _style_production_form(form)
        if form.is_valid():
            material_scrap = form.save()
            MaterialFlowService.ensure_material_scrap_items(material_scrap)
            _saved_feedback(request, '物料报废编辑成功')
            return redirect('production:material_scrap_list')
    else:
        form = MaterialScrapForm(instance=material_scrap)
        _style_production_form(form)
    production_plans = production_plan_scope(request.user).filter(
        status__in=[1, 2, 3]).order_by('-create_time')
    material_issues = production_record_scope(request.user, MaterialIssue).filter(
        status=3).order_by('-create_time')
    return render(request, 'production/material_scrap/form.html', {
        'form': form,
        'action': '编辑',
        'production_plans': production_plans,
        'material_issues': material_issues
    })


def material_scrap_detail(request, pk):
    """物料报废详情"""
    material_scrap = production_object_or_404(request.user,
        MaterialScrap.objects.select_related('material_issue', 'production_plan', 'created_by', 'approved_by'),
        pk=pk)
    MaterialFlowService.ensure_material_scrap_items(material_scrap)
    return render(request, 'production/material_scrap/detail.html', {
        'material_scrap': material_scrap,
        'item_rows': list(material_scrap.items.select_related('material_issue_item')),
    })


@require_POST
@transaction.atomic
def material_scrap_approve(request, pk):
    """审核物料报废"""
    material_scrap = production_object_or_404(request.user, MaterialScrap.objects.select_for_update(), pk=pk)
    if material_scrap.status != 1:
        messages.error(request, '当前单据状态不允许该操作')
        return redirect('production:material_scrap_list')
    MaterialFlowService.ensure_material_scrap_items(material_scrap)
    material_scrap.status = 2
    material_scrap.approved_by = request.user
    material_scrap.save()
    _saved_feedback(request, '物料报废已审核')
    return redirect('production:material_scrap_list')


@require_POST
def material_scrap_execute(request, pk):
    """执行物料报废"""
    material_scrap = production_object_or_404(request.user, MaterialScrap, pk=pk)
    try:
        MaterialFlowService.execute_material_scrap(material_scrap, request.user)
        _saved_feedback(request, '物料报废已执行并同步库存')
    except MaterialFlowError as exc:
        messages.error(request, str(exc))
    return redirect('production:material_scrap_list')


@require_POST
@transaction.atomic
def material_scrap_cancel(request, pk):
    """取消物料报废"""
    material_scrap = production_object_or_404(request.user, MaterialScrap.objects.select_for_update(), pk=pk)
    if material_scrap.status not in (1, 2):
        messages.error(request, '当前单据状态不允许该操作')
        return redirect('production:material_scrap_list')
    material_scrap.status = 4
    material_scrap.save()
    _saved_feedback(request, '物料报废已取消')
    return redirect('production:material_scrap_list')
