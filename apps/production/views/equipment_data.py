"""Equipment and data collection/datasource/mapping/task views."""
from django.shortcuts import render, redirect
from django.urls import reverse
from django.views.decorators.http import require_POST
from django.http import JsonResponse
from django.db import transaction
from django.db.models import Q, Count, Max
from django.utils import timezone
from django.contrib import messages

from ..access import (
    production_object_or_404,
    production_record_scope,
    production_task_scope,
)
from ..models import (
    Equipment,
    DataCollection,
    DataSource,
    DataCollectionRecord,
    DataMapping,
    ProductionDataPoint,
    DataCollectionTask,
)
from ..forms import (
    EquipmentForm,
    DataCollectionForm,
    DataSourceForm,
    DataMappingForm,
    DataCollectionTaskForm,
)
from ..services.data_collector import DataCollectorService

from ._shared import (
    _apply_request_user_defaults,
    _build_equipment_monitor_context,
    _delete_model_object,
    _get_paginated_queryset,
    _render_model_form,
    _saved_feedback,
    _scope_production_form,
    _style_production_form,
)


def equipment_list(request):
    """设备列表"""
    equipment_list = production_record_scope(request.user, Equipment).select_related(
        'department', 'responsible_person', 'creator'
    )
    status = request.GET.get('status', '').strip()
    if status:
        equipment_list = equipment_list.filter(status=status)
    page_obj, context = _get_paginated_queryset(
        request, equipment_list,
        search_fields=['name', 'code'],
        default_order='-create_time'
    )
    context['model_name'] = '设备'
    context['status'] = status
    context['status_choices'] = Equipment.STATUS_CHOICES
    return render(request, 'production/equipment/list.html', context)


def equipment_add(request):
    """添加设备"""
    return _render_model_form(
        request,
        EquipmentForm,
        'production/equipment/form.html',
        'production:equipment_list',
        '设备'
    )


def equipment_edit(request, pk):
    """编辑设备"""
    return _render_model_form(
        request,
        EquipmentForm,
        'production/equipment/form.html',
        'production:equipment_list',
        '设备',
        model_class=Equipment,
        pk=pk
    )


def equipment_delete(request, pk):
    """删除设备"""
    return _delete_model_object(
        request, Equipment, pk, 'production:equipment_list', '设备')


def equipment_detail(request, pk):
    """设备详情"""
    equipment = production_object_or_404(request.user, Equipment, pk=pk)
    recent_data = production_record_scope(request.user, DataCollection).filter(
        equipment=equipment
    ).order_by('-collect_time')[:20]
    data_points = production_record_scope(request.user, ProductionDataPoint).filter(equipment=equipment).order_by('-timestamp')[:100]
    current_task = production_task_scope(request.user).filter(
        equipment=equipment,
        status=2,
    ).select_related('plan', 'procedure', 'assignee').order_by('-create_time').first()
    recent_tasks = production_task_scope(request.user).filter(
        equipment=equipment
    ).select_related('plan', 'procedure', 'assignee').order_by('-create_time')[:6]
    maintenance_overdue = bool(
        equipment.next_maintenance and equipment.next_maintenance < timezone.now().date()
    )
    return render(request, 'production/equipment/detail.html',
                  {
                      'equipment': equipment,
                      'recent_data': recent_data,
                      'data_points': data_points,
                      'recent_tasks': recent_tasks,
                      'current_task': current_task,
                      'maintenance_overdue': maintenance_overdue,
                  })


def equipment_monitor(request):
    """设备监控"""
    context = _build_equipment_monitor_context(request.user)
    return render(request, 'production/monitor/index.html', context)


def data_collection_list(request):
    """数据采集列表"""
    collections = production_record_scope(request.user, DataCollection).select_related(
        'equipment', 'task', 'created_by'
    )
    selected_equipment = request.GET.get('equipment', '').strip()
    selected_task = request.GET.get('task', '').strip()
    status = request.GET.get('status', '').strip()
    if selected_equipment:
        collections = collections.filter(equipment_id=selected_equipment)
    if selected_task:
        collections = collections.filter(task_id=selected_task)
    if status == 'normal':
        collections = collections.filter(is_normal=True)
    elif status == 'abnormal':
        collections = collections.filter(is_normal=False)
    page_obj, context = _get_paginated_queryset(
        request, collections,
        search_fields=['parameter_name', 'task__name', 'task__code', 'equipment__name', 'equipment__code'],
        default_order='-collect_time'
    )
    summary = collections.aggregate(
        total=Count('id'),
        abnormal_count=Count('id', filter=Q(is_normal=False)),
        equipment_count=Count('equipment', distinct=True),
        task_count=Count('task', distinct=True),
        latest_collect_time=Max('collect_time'),
    )
    context['equipments'] = production_record_scope(request.user, Equipment).order_by('name')
    context['tasks'] = production_task_scope(request.user).select_related('plan').order_by('name')
    context['selected_equipment'] = selected_equipment
    context['selected_task'] = selected_task
    context['selected_status'] = status
    context['summary'] = summary
    return render(request, 'production/data/list.html', context)


def data_collection_add(request):
    """添加数据采集"""
    return _render_model_form(
        request,
        DataCollectionForm,
        'production/data/form.html',
        'production:data_collection_list',
        '数据采集'
    )


def data_chart(request, equipment_id):
    """数据图表"""
    equipment = production_object_or_404(request.user, Equipment, pk=equipment_id)
    data_points = production_record_scope(request.user, ProductionDataPoint).filter(
        equipment=equipment).order_by('-timestamp')[:100]
    return render(request, 'production/data/chart.html',
                  {'equipment': equipment, 'data_points': data_points})

def data_source_list(request):
    """数据源列表"""
    sources = production_record_scope(request.user, DataSource).annotate(
        mapping_count=Count('mappings', distinct=True),
        collection_count=Count('collections', distinct=True),
    ).all()
    source_type = request.GET.get('source_type', '').strip()
    if source_type:
        sources = sources.filter(source_type=source_type)
    page_obj, context = _get_paginated_queryset(
        request, sources,
        search_fields=['name', 'code'],
        default_order='-create_time'
    )
    summary = sources.aggregate(
        total=Count('id'),
        active_count=Count('id', filter=Q(is_active=True)),
        issue_count=Count('id', filter=Q(error_count__gt=0)),
        never_collected_count=Count('id', filter=Q(last_collection_time__isnull=True)),
    )
    context['source_type'] = source_type
    context['source_types'] = DataSource.SOURCE_TYPES
    context['summary'] = summary
    return render(request, 'production/data/source_list.html', context)


def data_source_add(request):
    """添加数据源"""
    if request.method == 'POST':
        form = DataSourceForm(request.POST)
        _style_production_form(form)
        if form.is_valid():
            source = form.save(commit=False)
            _apply_request_user_defaults(source, request.user)
            source.save()
            _saved_feedback(request, '数据源添加成功')
            return redirect('production:data_source_list')
    else:
        form = DataSourceForm()
        _style_production_form(form)
    return render(request, 'production/data/source_form.html',
                  {'form': form, 'action': '添加'})


def data_source_detail(request, pk):
    """数据源详情"""
    source = production_object_or_404(request.user, DataSource, pk=pk)
    mappings = source.mappings.all().order_by('sort', 'id')
    records = source.collections.all().order_by('-collection_time')[:20]
    active_mapping_names = {item.name for item in mappings.filter(is_active=True)}
    mapping_readiness = {
        'equipment_linked': 'equipment_id' in active_mapping_names or 'equipment_code' in active_mapping_names,
        'timestamp_linked': 'timestamp' in active_mapping_names,
        'mapping_count': mappings.filter(is_active=True).count(),
    }
    return render(request, 'production/data/source_detail.html',
                  {
                      'source': source,
                      'mappings': mappings,
                      'records': records,
                      'mapping_readiness': mapping_readiness,
                  })


def data_source_edit(request, pk):
    """编辑数据源"""
    source = production_object_or_404(request.user, DataSource, pk=pk)
    if request.method == 'POST':
        form = DataSourceForm(request.POST, instance=source)
        _style_production_form(form)
        if form.is_valid():
            source = form.save(commit=False)
            _apply_request_user_defaults(source, request.user)
            source.save()
            _saved_feedback(request, '数据源编辑成功')
            return redirect('production:data_source_list')
    else:
        form = DataSourceForm(instance=source)
        _style_production_form(form)
    return render(request, 'production/data/source_form.html',
                  {'form': form, 'action': '编辑'})


def data_source_delete(request, pk):
    """删除数据源"""
    source = production_object_or_404(request.user, DataSource, pk=pk)
    source.delete()

    if request.headers.get('x-requested-with') == 'XMLHttpRequest' or request.POST:
        return JsonResponse({'code': 0, 'msg': '删除成功'})

    _saved_feedback(request, '数据源删除成功')
    return redirect('production:data_source_list')


def data_source_test(request, pk):
    """测试数据源连接"""
    source = production_object_or_404(request.user, DataSource, pk=pk)
    service = DataCollectorService()
    try:
        result = service._test_connection(source)
        if result['success']:
            _saved_feedback(request, result['message'])
        else:
            messages.error(request, result['message'])
    except Exception as e:
        messages.error(request, f'连接测试失败: {str(e)}')
    return redirect('production:data_source_detail', pk=pk)


def data_source_collect(request, pk):
    """手动采集数据源"""
    source = production_object_or_404(request.user, DataSource, pk=pk)
    service = DataCollectorService()
    try:
        result = service.collect_data(source)
        if request.headers.get('x-requested-with') == 'XMLHttpRequest' or request.POST:
            if result.get('success'):
                return JsonResponse({
                    'code': 0,
                    'msg': '采集成功',
                    'data': {
                        'record_count': result.get('record_count', 0),
                        'success_count': result.get('success_count', 0),
                        'error_count': result.get('error_count', 0)
                    }
                })
            else:
                return JsonResponse({
                    'code': 1,
                    'msg': f"手动采集失败：{result.get('error', '未知错误')}"
                })

        if result.get('success'):
            _saved_feedback(
                request,
                f"手动采集成功，处理 {result.get('record_count', 0)} 条，成功 {result.get('success_count', 0)} 条，异常 {result.get('error_count', 0)} 条"
            )
        else:
            messages.error(request, f"手动采集失败：{result.get('error', '未知错误')}")
    except Exception as e:
        if request.headers.get('x-requested-with') == 'XMLHttpRequest' or request.POST:
            return JsonResponse({
                'code': 1,
                'msg': f'手动采集失败: {str(e)}'
            })
        messages.error(request, f'手动采集失败: {str(e)}')
    return redirect('production:data_source_list')


def data_mapping_list(request):
    """数据映射列表"""
    mappings = production_record_scope(request.user, DataMapping).select_related('data_source')
    data_source_id = request.GET.get('data_source', '').strip()
    current_source = None
    if data_source_id:
        current_source = production_object_or_404(request.user, DataSource, pk=data_source_id)
        mappings = mappings.filter(data_source=current_source)
    page_obj, context = _get_paginated_queryset(
        request, mappings,
        search_fields=['name'],
        default_order='sort'
    )
    summary = mappings.aggregate(
        total=Count('id'),
        active_count=Count('id', filter=Q(is_active=True)),
        required_count=Count('id', filter=Q(is_required=True)),
        transformed_count=Count('id', filter=~Q(transform_type='none')),
    )
    context['current_source'] = current_source
    context['source_options'] = production_record_scope(
        request.user, DataSource).order_by('name')
    context['summary'] = summary
    return render(request, 'production/data/mapping_list.html', context)


def data_mapping_add(request):
    """添加数据映射"""
    if request.method == 'POST':
        form = DataMappingForm(request.POST)
        _style_production_form(form)
        _scope_production_form(request.user, form)
        if form.is_valid():
            mapping = form.save()
            _saved_feedback(request, '数据映射添加成功')
            return redirect(f"{reverse('production:data_mapping_list')}?data_source={mapping.data_source_id}")
    else:
        form = DataMappingForm(initial={'data_source': request.GET.get('data_source')})
        _style_production_form(form)
        _scope_production_form(request.user, form)
    return render(request, 'production/data/mapping_form.html',
                  {'form': form, 'action': '添加'})


def data_mapping_edit(request, pk):
    """编辑数据映射"""
    mapping = production_object_or_404(request.user, DataMapping, pk=pk)
    if request.method == 'POST':
        form = DataMappingForm(request.POST, instance=mapping)
        _style_production_form(form)
        _scope_production_form(request.user, form)
        if form.is_valid():
            mapping = form.save()
            _saved_feedback(request, '数据映射编辑成功')
            return redirect(f"{reverse('production:data_mapping_list')}?data_source={mapping.data_source_id}")
    else:
        form = DataMappingForm(instance=mapping)
        _style_production_form(form)
        _scope_production_form(request.user, form)
    return render(request, 'production/data/mapping_form.html',
                  {'form': form, 'action': '编辑'})


def data_mapping_delete(request, pk):
    """删除数据映射"""
    mapping = production_object_or_404(request.user, DataMapping, pk=pk)
    data_source_id = mapping.data_source_id
    mapping.delete()

    if request.headers.get('x-requested-with') == 'XMLHttpRequest' or request.POST:
        return JsonResponse({'code': 0, 'msg': '删除成功'})

    _saved_feedback(request, '数据映射删除成功')
    return redirect(f"{reverse('production:data_mapping_list')}?data_source={data_source_id}")


@transaction.atomic
def data_mapping_update_sort(request):
    """更新数据映射排序"""
    if request.method == 'POST':
        mapping_id = request.POST.get('mapping_id')
        sort_value = request.POST.get('sort')
        if mapping_id and sort_value is not None:
            mapping = production_object_or_404(request.user, DataMapping, pk=mapping_id)
            mapping.sort = sort_value
            mapping.save(update_fields=['sort'])
            return JsonResponse({'code': 0, 'msg': '排序更新成功'})
    return JsonResponse({'code': 1, 'msg': '参数错误'})


def data_collection_record_list(request):
    """数据采集记录列表"""
    records = production_record_scope(request.user, DataCollectionRecord).select_related('data_source')
    selected_status = request.GET.get('status', '').strip()
    if selected_status:
        records = records.filter(status=selected_status)
    page_obj, context = _get_paginated_queryset(
        request, records,
        search_fields=['data_source__name', 'status', 'error_message'],
        default_order='-collection_time'
    )
    summary = records.aggregate(
        total=Count('id'),
        success_count=Count('id', filter=Q(status='success')),
        partial_count=Count('id', filter=Q(status='partial')),
        failed_count=Count('id', filter=Q(status='failed')),
    )
    context.update({
        'summary': summary,
        'selected_status': selected_status,
        'status_choices': DataCollectionRecord.STATUS_CHOICES,
    })
    return render(
        request,
        'production/data_collection_record/list.html',
        context)


def data_collection_record_detail(request, pk):
    """数据采集记录详情"""
    record = production_object_or_404(request.user, DataCollectionRecord, pk=pk)
    return render(request,
                  'production/data_collection_record/detail.html',
                  {'record': record})


def data_point_list(request):
    """生产数据点列表"""
    points = production_record_scope(request.user, ProductionDataPoint).select_related(
        'equipment', 'data_source', 'task', 'procedure'
    )
    selected_equipment = request.GET.get('equipment', '').strip()
    selected_source = request.GET.get('data_source', '').strip()
    if selected_equipment:
        points = points.filter(equipment_id=selected_equipment)
    if selected_source:
        points = points.filter(data_source_id=selected_source)
    page_obj, context = _get_paginated_queryset(
        request, points,
        search_fields=['metric_name', 'equipment__name', 'equipment__code'],
        default_order='-timestamp'
    )
    summary = points.aggregate(
        total=Count('id'),
        equipment_count=Count('equipment', distinct=True),
        metric_count=Count('metric_name', distinct=True),
        latest_timestamp=Max('timestamp'),
    )
    context.update({
        'summary': summary,
        'equipments': production_record_scope(request.user, Equipment).order_by('name'),
        'data_sources': production_record_scope(request.user, DataSource).filter(is_active=True).order_by('name'),
        'selected_equipment': selected_equipment,
        'selected_source': selected_source,
    })
    return render(request, 'production/data_point/list.html', context)


def data_collection_task_list(request):
    """数据采集任务列表"""
    tasks = production_record_scope(request.user, DataCollectionTask).prefetch_related('data_sources')
    selected_status = request.GET.get('status', '').strip()
    if selected_status:
        tasks = tasks.filter(status=selected_status)
    page_obj, context = _get_paginated_queryset(
        request, tasks,
        search_fields=['name'],
        default_order='-create_time'
    )
    summary = tasks.aggregate(
        total=Count('id'),
        active_count=Count('id', filter=Q(is_active=True)),
        scheduled_count=Count('id', filter=Q(task_type='scheduled')),
        completed_count=Count('id', filter=Q(status='completed')),
    )
    context.update({
        'summary': summary,
        'selected_status': selected_status,
        'status_choices': DataCollectionTask.STATUS_CHOICES,
    })
    return render(
        request,
        'production/data_collection_task/list.html',
        context)


def data_collection_task_add(request):
    """添加数据采集任务"""
    if request.method == 'POST':
        form = DataCollectionTaskForm(request.POST)
        _style_production_form(form)
        _scope_production_form(request.user, form)
        if form.is_valid():
            task = form.save(commit=False)
            _apply_request_user_defaults(task, request.user)
            task.save()
            form.save_m2m()
            _saved_feedback(request, '数据采集任务添加成功')
            return redirect('production:data_collection_task_list')
    else:
        form = DataCollectionTaskForm()
        _style_production_form(form)
        _scope_production_form(request.user, form)
    return render(request,
                  'production/data_collection_task/form.html',
                  {'form': form,
                   'action': '添加'})


def data_collection_task_edit(request, pk):
    """编辑数据采集任务"""
    task = production_object_or_404(request.user, DataCollectionTask, pk=pk)
    if request.method == 'POST':
        form = DataCollectionTaskForm(request.POST, instance=task)
        _style_production_form(form)
        _scope_production_form(request.user, form)
        if form.is_valid():
            task = form.save(commit=False)
            _apply_request_user_defaults(task, request.user)
            task.save()
            form.save_m2m()
            _saved_feedback(request, '数据采集任务编辑成功')
            return redirect('production:data_collection_task_list')
    else:
        form = DataCollectionTaskForm(instance=task)
        _style_production_form(form)
        _scope_production_form(request.user, form)
    return render(request,
                  'production/data_collection_task/form.html',
                  {'form': form,
                   'action': '编辑'})


def data_collection_task_delete(request, pk):
    """删除数据采集任务"""
    task = production_object_or_404(request.user, DataCollectionTask, pk=pk)
    task.delete()
    _saved_feedback(request, '数据采集任务删除成功')
    return redirect('production:data_collection_task_list')


def data_collection_task_trigger(request, pk):
    """触发数据采集任务"""
    task = production_object_or_404(request.user, DataCollectionTask, pk=pk)
    service = DataCollectorService()
    try:
        result = service.execute_task(task)
        if result.get('success'):
            _saved_feedback(
                request,
                f"任务执行成功，已完成 {result.get('success_count', 0)} 个数据源采集")
        else:
            messages.warning(
                request,
                f"任务已执行，但有 {result.get('failed_count', 0)} 个数据源采集失败")
    except Exception as e:
        messages.error(request, f'任务执行失败: {str(e)}')
    return redirect('production:data_collection_task_list')
