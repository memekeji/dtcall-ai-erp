"""Private helpers shared by the production views package.

All ``_`` prefixed helpers extracted from the original monolithic
``apps.production.views`` module live here so that every view submodule can
reuse them without duplicating code. Behaviour is unchanged.
"""
from django.shortcuts import render, redirect
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from django.core.paginator import Paginator
from django.contrib import messages
from django import forms as django_forms
from datetime import datetime
from decimal import Decimal

from apps.user.department_scope import (
    filter_departments_by_scope,
    filter_employees_by_department,
)
from apps.inventory.models import StockIn, StockOut, StockTransaction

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
    ProductionDataPoint,
    DataCollection,
)
from ..forms import ProductionPlanForm, ProductionTaskForm
from ..services.material_flow_service import MaterialFlowService
from ..services.monitoring_service import EquipmentMonitorService, AlertRuleService


def _saved_feedback(request, message):
    messages.success(request, message, extra_tags='production-saved')


def _style_production_form(form):
    """统一生产模块表单控件样式，使其与项目现有 layui 风格一致。"""
    for field in form.fields.values():
        widget = field.widget
        attrs = widget.attrs
        attrs.pop('class', None)
        if isinstance(widget, django_forms.CheckboxInput):
            continue
        if isinstance(widget, django_forms.Textarea):
            attrs['class'] = 'layui-textarea'
            attrs.setdefault('rows', 3)
        else:
            attrs['class'] = 'layui-input'
        if not attrs.get('placeholder') and field.label:
            attrs['placeholder'] = f'请输入{field.label}' if not isinstance(widget, (django_forms.Select, django_forms.SelectMultiple)) else f'请选择{field.label}'
    return form


def _apply_request_user_defaults(obj, request_user):
    """统一补齐新增单据的责任人字段，保证数据可追溯。"""
    for field_name in ('creator', 'created_by', 'confirmed_by'):
        field_id_name = f'{field_name}_id'
        if hasattr(obj, field_id_name) and not getattr(obj, field_id_name, None):
            setattr(obj, field_name, request_user)
    return obj


def _style_production_formset(formset):
    """统一内联表单集样式。"""
    for form in list(formset.forms) + [formset.empty_form]:
        _style_production_form(form)
        if 'DELETE' in form.fields:
            form.fields['DELETE'].label = '删除'
    return formset


def _build_equipment_monitor_context(user):
    """统一构建设备监控页上下文，避免不同入口上下文字段漂移。"""
    service = EquipmentMonitorService(user=user)
    alert_service = AlertRuleService()
    equipment_status = []
    visible_equipment_ids = set(
        production_record_scope(user, Equipment).values_list('pk', flat=True)
    )
    raw_status_list = service.get_all_equipment_status()

    for raw_status in raw_status_list:
        equipment = raw_status.get('equipment') or {}
        if equipment.get('id') not in visible_equipment_ids:
            continue
        current_task = raw_status.get('current_task') or {}
        latest_data = raw_status.get('latest_data') or {}
        latest_metric_value = latest_data.get('metric_value')
        if latest_metric_value is None:
            latest_metric_value = latest_data.get('parameter_value')
        latest_metric_unit = latest_data.get('metric_unit') or latest_data.get('unit') or ''
        latest_metric_name = latest_data.get('metric_name') or latest_data.get('parameter_name') or ''
        latest_timestamp = latest_data.get('timestamp')
        equipment_status.append({
            'id': equipment.get('id'),
            'code': equipment.get('code') or '-',
            'name': equipment.get('name') or '-',
            'status': equipment.get('status'),
            'status_display': equipment.get('status_display') or '未知',
            'location': equipment.get('location') or '-',
            'department': equipment.get('department') or '-',
            'responsible_person': equipment.get('responsible_person') or '-',
            'current_task': current_task or None,
            'task_name': current_task.get('name') or '-',
            'task_code': current_task.get('code') or '',
            'progress': current_task.get('progress') if current_task else None,
            'latest_metric_name': latest_metric_name,
            'latest_metric_value': latest_metric_value,
            'latest_metric_unit': latest_metric_unit,
            'latest_timestamp': latest_timestamp,
            'alert_count': len(raw_status.get('alerts') or []),
        })

    alerts = [
        alert for alert in alert_service.get_all_alerts(limit=50)
        if alert.get('equipment_id') in visible_equipment_ids
    ]
    active_alerts = [alert for alert in alerts if not alert.get('acknowledged')]

    normal_count = sum(1 for item in equipment_status if item['status'] == 1)
    maintenance_count = sum(1 for item in equipment_status if item['status'] == 2)
    stopped_count = sum(1 for item in equipment_status if item['status'] == 3)
    scrap_count = sum(1 for item in equipment_status if item['status'] not in (1, 2, 3))

    return {
        'equipment_status': equipment_status,
        'normal_count': normal_count,
        'maintenance_count': maintenance_count,
        'stopped_count': stopped_count,
        'scrap_count': scrap_count,
        'total_count': len(equipment_status),
        'active_alert_count': len(active_alerts),
        'active_alerts': active_alerts[:8],
        'data_point_count': production_record_scope(user, ProductionDataPoint).count(),
        'collection_count': production_record_scope(user, DataCollection).count(),
        'task_count': production_task_scope(user).count(),
        'has_live_data': production_record_scope(user, ProductionDataPoint).exists() or
                         production_record_scope(user, DataCollection).exists(),
        'last_refresh_time': timezone.now(),
    }


def _sync_procedure_set_metrics(procedure_set):
    total_time = Decimal('0')
    total_cost = Decimal('0')
    for item in procedure_set.proceduresetitem_set.select_related('procedure').all():
        estimated_time = Decimal(str(item.estimated_time or 0))
        procedure_cost = Decimal(str(item.procedure.cost_per_hour or 0))
        total_time += estimated_time
        total_cost += estimated_time * procedure_cost
    procedure_set.total_time = total_time
    procedure_set.total_cost = total_cost
    procedure_set.save(update_fields=['total_time', 'total_cost', 'update_time'])
    return procedure_set


def _sync_process_route_metrics(route):
    total_time = Decimal('0')
    total_cost = Decimal('0')
    for item in route.processrouteitem_set.select_related('procedure').all():
        estimated_time = Decimal(str(item.estimated_time or 0))
        procedure_cost = Decimal(str(item.procedure.cost_per_hour or 0))
        total_time += estimated_time
        total_cost += estimated_time * procedure_cost
    route.total_time = total_time
    route.total_cost = total_cost
    route.save(update_fields=['total_time', 'total_cost', 'update_time'])
    return route


def _render_inline_form_page(
        request,
        form_class,
        formset_class,
        template_name,
        success_route,
        success_label,
        model_class=None,
        pk=None,
        after_save=None,
        extra_context=None):
    """渲染主表 + 明细行的结构化表单页。"""
    instance = production_object_or_404(request.user, model_class, pk=pk) if model_class and pk else None
    action = '编辑' if instance else '添加'

    if request.method == 'POST':
        form = form_class(request.POST, instance=instance)
        formset = formset_class(request.POST, instance=instance or form.instance, prefix='items')
        _style_production_form(form)
        _style_production_formset(formset)
        _scope_production_form(request.user, form)
        if form.is_valid() and formset.is_valid():
            with transaction.atomic():
                obj = form.save(commit=False)
                _apply_request_user_defaults(obj, request.user)
                obj.save()
                if hasattr(form, 'save_m2m'):
                    form.save_m2m()
                formset.instance = obj
                formset.save()
                if after_save:
                    after_save(obj)
            _saved_feedback(request, f'{success_label}{action}成功')
            return redirect(success_route)
    else:
        form = form_class(instance=instance)
        formset = formset_class(instance=instance, prefix='items')
        _style_production_form(form)
        _style_production_formset(formset)
        _scope_production_form(request.user, form)

    context = {
        'form': form,
        'formset': formset,
        'action': action,
    }
    if extra_context:
        context.update(extra_context)
    return render(request, template_name, context)


def _build_resource_consumption_payload(task):
    payload = []
    for item in task.resource_consumptions.order_by('-consumption_time'):
        payload.append({
            'resource_type': item.resource_type,
            'resource_name': item.resource_name,
            'consumed_quantity': str(item.consumed_quantity),
            'unit': item.unit,
            'cost': str(item.cost),
            'consumption_time': item.consumption_time.isoformat() if item.consumption_time else '',
        })
    return payload


def _initialize_form_with_query_data(form, request, mapping):
    for field_name, query_name in mapping.items():
        value = request.GET.get(query_name)
        if value and field_name in form.fields and not form.initial.get(field_name):
            form.initial[field_name] = value
    return form


def _ensure_day_plan_defaults(day_plan, request_user):
    if not day_plan.code:
        day_plan.code = MaterialFlowService.generate_code('DPL')
    if not day_plan.creator_id:
        day_plan.creator = request_user
    if day_plan.production_plan_id:
        plan = day_plan.production_plan
        if not day_plan.name:
            day_plan.name = f'{plan.name}日计划'
        if not day_plan.quantity:
            day_plan.quantity = plan.quantity
        if not day_plan.manager_id and plan.manager_id:
            day_plan.manager = plan.manager
        if not day_plan.plan_date:
            day_plan.plan_date = plan.plan_start_date
    return day_plan


def _apply_order_change(change):
    plan = change.production_plan
    new_value = change.new_value or {}
    change_type = (change.change_type or '').strip()

    if change_type == 'quantity':
        quantity = Decimal(str(new_value.get('quantity') or 0))
        if quantity <= 0:
            raise ValueError('数量变更后的值必须大于 0')
        plan.quantity = quantity
        plan.save(update_fields=['quantity', 'update_time'])
        for day_plan in plan.day_plans.all():
            day_plan.quantity = quantity
            day_plan.save(update_fields=['quantity', 'update_time'])
        for material_request in plan.material_requests.filter(status__in=[1, 2]):
            material_request.items.all().delete()
            MaterialFlowService.ensure_material_request_items(material_request)
        for material_issue in plan.material_issues.filter(status__in=[1, 2]):
            material_issue.items.all().delete()
            MaterialFlowService.ensure_material_issue_items(material_issue)
    elif change_type == 'date':
        start_date = new_value.get('plan_start_date')
        end_date = new_value.get('plan_end_date')
        if isinstance(start_date, str) and start_date:
            start_date = datetime.strptime(start_date, '%Y-%m-%d').date()
        if isinstance(end_date, str) and end_date:
            end_date = datetime.strptime(end_date, '%Y-%m-%d').date()
        if start_date:
            plan.plan_start_date = start_date
        if end_date:
            plan.plan_end_date = end_date
        plan.save(update_fields=['plan_start_date', 'plan_end_date', 'update_time'])
        if start_date:
            for day_plan in plan.day_plans.filter(status__in=[1, 2]):
                day_plan.plan_date = start_date
                day_plan.save(update_fields=['plan_date', 'update_time'])
    elif change_type == 'spec':
        if plan.product_id:
            plan.product.specs = new_value.get('specs', '')
            plan.product.save(update_fields=['specs'])
    else:
        detail = new_value.get('value', '')
        change_note = f'[{timezone.now():%Y-%m-%d %H:%M}] 订单变更：{detail}'
        plan.description = f'{plan.description}\n{change_note}'.strip()
        plan.save(update_fields=['description', 'update_time'])

    change.status = 3
    change.executed_time = timezone.now()
    change.save(update_fields=['status', 'executed_time'])
    return plan


def _get_paginated_queryset(
        request,
        queryset,
        search_fields=None,
        default_order='-create_time',
        select_related=None,
        prefetch_related=None):
    """通用的分页查询辅助函数，支持关联查询优化"""
    if queryset.model._meta.app_label == 'production':
        queryset = production_record_scope(request.user, queryset.model, queryset)
    search = request.GET.get('search', '').strip()
    order = request.GET.get('order', default_order)

    if search and search_fields:
        query = Q()
        for field in search_fields:
            query |= Q(**{f'{field}__icontains': search})
        queryset = queryset.filter(query)

    if select_related:
        queryset = queryset.select_related(*select_related)

    if prefetch_related:
        queryset = queryset.prefetch_related(*prefetch_related)

    paginator = Paginator(queryset.order_by(order), 20)
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)

    context = {
        'page_obj': page_obj,
        'search': search,
        'order': order,
    }
    return page_obj, context


def _build_copy_code(model_class, source_code):
    """为复制对象生成不冲突的新编号"""
    base_code = f'{source_code}_COPY'
    candidate_code = base_code
    suffix = 1

    while model_class.objects.filter(code=candidate_code).exists():
        suffix += 1
        candidate_code = f'{base_code}{suffix}'

    return candidate_code


def _render_paginated_list(
        request,
        queryset,
        template_name,
        model_name,
        search_fields=None,
        default_order='-create_time',
        extra_context=None):
    """渲染标准分页列表页。"""
    if queryset.model._meta.app_label == 'production':
        queryset = production_record_scope(request.user, queryset.model, queryset)
    page_obj, context = _get_paginated_queryset(
        request,
        queryset,
        search_fields=search_fields,
        default_order=default_order
    )
    context['model_name'] = model_name
    if extra_context:
        context.update(extra_context)
    return render(request, template_name, context)


def _render_model_form(
        request,
        form_class,
        template_name,
        success_route,
        success_label,
        model_class=None,
        pk=None,
        extra_context=None):
    """渲染标准新增/编辑表单页。"""
    source = _production_write_source(request.user, model_class)
    instance = production_object_or_404(request.user, source, pk=pk) if model_class and pk else None
    action = '编辑' if instance else '添加'
    form = form_class(request.POST if request.method == 'POST' else None, instance=instance)
    _style_production_form(form)
    if form_class in (ProductionPlanForm, ProductionTaskForm):
        _scope_assignment_choices(request.user, form, instance)

    if request.method == 'POST':
        if form.is_valid():
            obj = form.save(commit=False)
            _apply_request_user_defaults(obj, request.user)
            obj.save()
            if hasattr(form, 'save_m2m'):
                form.save_m2m()
            _saved_feedback(request, f'{success_label}{action}成功')
            return redirect(success_route)
    context = {'form': form, 'action': action}
    if extra_context:
        context.update(extra_context)
    return render(request, template_name, context)


def _production_write_source(user, model):
    if model is ProductionPlan:
        return production_plan_scope(user, write=True)
    if model is ProductionTask:
        return production_task_scope(user, write=True)
    return model


def _scope_production_form(user, form):
    for field in form.fields.values():
        queryset = getattr(field, 'queryset', None)
        if queryset is not None and queryset.model._meta.app_label == 'production':
            field.queryset = production_record_scope(user, queryset.model, queryset)
    return form


def _scope_assignment_choices(user, form, instance):
    _scope_production_form(user, form)
    for name in ('manager', 'assignee'):
        if name in form.fields:
            field = form.fields[name]
            candidates = field.queryset.filter(is_active=True, status=1)
            field.queryset = filter_employees_by_department(candidates, user) | candidates.filter(pk=user.pk)
            if instance and getattr(instance, f'{name}_id'):
                field.queryset |= candidates.filter(pk=getattr(instance, f'{name}_id'))
    if 'department' in form.fields:
        field = form.fields['department']
        field.queryset = filter_departments_by_scope(field.queryset, user)
        if instance and instance.department_id:
            field.queryset |= field.queryset.model.objects.filter(pk=instance.department_id)
    if 'plan' in form.fields:
        plans = production_plan_scope(user, write=True)
        if instance:
            plans |= ProductionPlan.objects.filter(pk=instance.plan_id)
        form.fields['plan'].queryset = plans


def _delete_model_object(request, model_class, pk, success_route, success_label):
    """删除标准模型对象并跳回列表页。"""
    source = _production_write_source(request.user, model_class)
    obj = production_object_or_404(request.user, source, pk=pk)
    obj.delete()
    _saved_feedback(request, f'{success_label}删除成功')
    return redirect(success_route)

def _posted_inventory_document(request, document, inbound=False):
    if document.status != 3 or not request.user.has_perm(f'user.view_stock_{"in" if inbound else "out"}'):
        return None
    warehouse_code = StockTransaction.objects.filter(
        reference_type=type(document).__name__, reference_id=document.pk,
    ).order_by('pk').values_list('transaction_code', flat=True).first()
    return (StockIn if inbound else StockOut).objects.filter(code=warehouse_code).only('id', 'code').first()
