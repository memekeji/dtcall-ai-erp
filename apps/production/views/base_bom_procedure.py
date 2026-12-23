"""Base info views: procedures, procedure sets, BOM, SOP, process routes."""
from django.shortcuts import render, redirect
from django.db.models import Count

from ..access import (
    production_bom_scope,
    production_object_or_404,
    production_record_scope,
    production_route_scope,
)
from ..models import (
    ProductionProcedure,
    ProcedureSet,
    BOM,
    SOP,
    ProcessRoute,
    Equipment,
    DataSource,
    DataCollectionTask,
)
from ..forms import (
    ProductionProcedureForm,
    ProcedureSetForm,
    ProcedureSetItemInlineFormSet,
    BOMForm,
    BOMItemInlineFormSet,
    SOPForm,
    ProcessRouteForm,
    ProcessRouteItemInlineFormSet,
)
from ..services.material_flow_service import MaterialFlowService

from ._shared import (
    _build_copy_code,
    _delete_model_object,
    _render_inline_form_page,
    _render_model_form,
    _render_paginated_list,
    _saved_feedback,
    _sync_procedure_set_metrics,
    _sync_process_route_metrics,
)


def baseinfo_index(request):
    """基础信息首页"""
    context = {
        'procedure_count': production_record_scope(request.user, ProductionProcedure).count(),
        'procedureset_count': production_record_scope(request.user, ProcedureSet).count(),
        'bom_count': production_bom_scope(request.user).count(),
        'equipment_count': production_record_scope(request.user, Equipment).count(),
        'process_route_count': production_route_scope(request.user).count(),
        'data_source_count': production_record_scope(request.user, DataSource).count(),
        'data_task_count': production_record_scope(request.user, DataCollectionTask).count(),
    }
    return render(request, 'production/baseinfo/index.html', context)


def procedure_list(request):
    """基本工序列表"""
    return _render_paginated_list(
        request,
        production_record_scope(request.user, ProductionProcedure),
        'production/procedure/list.html',
        '基本工序',
        search_fields=['name', 'code'],
        default_order='-create_time'
    )


def procedure_add(request):
    """添加工序"""
    return _render_model_form(
        request,
        ProductionProcedureForm,
        'production/procedure/form.html',
        'production:procedure_list',
        '工序'
    )


def procedure_edit(request, pk):
    """编辑工序"""
    return _render_model_form(
        request,
        ProductionProcedureForm,
        'production/procedure/form.html',
        'production:procedure_list',
        '工序',
        model_class=ProductionProcedure,
        pk=pk
    )


def procedure_delete(request, pk):
    """删除工序"""
    return _delete_model_object(
        request, ProductionProcedure, pk, 'production:procedure_list', '工序')


def procedureset_list(request):
    """工序集列表"""
    return _render_paginated_list(
        request,
        production_record_scope(request.user, ProcedureSet).annotate(item_count=Count('proceduresetitem')),
        'production/procedureset/list.html',
        '工序集',
        search_fields=['name', 'code'],
        default_order='-create_time'
    )


def procedureset_add(request):
    """添加工序集"""
    return _render_inline_form_page(
        request,
        ProcedureSetForm,
        ProcedureSetItemInlineFormSet,
        'production/procedureset/form.html',
        'production:procedureset_list',
        '工序集',
        after_save=_sync_procedure_set_metrics,
    )


def procedureset_edit(request, pk):
    """编辑工序集"""
    return _render_inline_form_page(
        request,
        ProcedureSetForm,
        ProcedureSetItemInlineFormSet,
        'production/procedureset/form.html',
        'production:procedureset_list',
        '工序集',
        model_class=ProcedureSet,
        pk=pk,
        after_save=_sync_procedure_set_metrics,
    )


def procedureset_delete(request, pk):
    """删除工序集"""
    return _delete_model_object(
        request, ProcedureSet, pk, 'production:procedureset_list', '工序集')


def procedureset_detail(request, pk):
    """工序集详情"""
    procedureset = production_object_or_404(request.user, ProcedureSet, pk=pk)
    items = procedureset.proceduresetitem_set.select_related('procedure').all().order_by('sequence')
    return render(
        request,
        'production/procedureset/detail.html',
        {
            'procedureset': procedureset,
            'items': items,
        },
    )


def bom_list(request):
    """BOM列表"""
    return _render_paginated_list(
        request,
        production_bom_scope(request.user).select_related('product', 'creator').annotate(item_count=Count('items')),
        'production/bom/list.html',
        'BOM',
        search_fields=['name', 'code'],
        default_order='-create_time'
    )


def bom_add(request):
    """添加BOM"""
    return _render_inline_form_page(
        request,
        BOMForm,
        BOMItemInlineFormSet,
        'production/bom/form.html',
        'production:bom_list',
        'BOM'
    )


def bom_edit(request, pk):
    """编辑BOM"""
    return _render_inline_form_page(
        request,
        BOMForm,
        BOMItemInlineFormSet,
        'production/bom/form.html',
        'production:bom_list',
        'BOM',
        model_class=BOM,
        pk=pk
    )


def bom_delete(request, pk):
    """删除BOM"""
    return _delete_model_object(request, BOM, pk, 'production:bom_list', 'BOM')


def bom_detail(request, pk):
    """BOM详情"""
    bom = production_object_or_404(request.user, production_bom_scope(request.user), pk=pk)
    items = MaterialFlowService.build_bom_inventory_snapshot(bom)
    total_cost = sum([row['item'].total_cost for row in items if row['item'].total_cost])
    return render(request, 'production/bom/detail.html',
                  {'bom': bom, 'items': items, 'total_cost': total_cost})


def bom_copy(request, pk):
    """复制BOM"""
    bom = production_object_or_404(request.user, production_bom_scope(request.user), pk=pk)
    items = list(bom.items.all())

    bom.pk = None
    bom.code = _build_copy_code(BOM, bom.code)
    bom.name = f'{bom.name}-副本'
    bom.status = True
    bom.save()

    for item in items:
        item.pk = None
        item.bom = bom
        item.save()

    _saved_feedback(request, 'BOM复制成功')
    return redirect('production:bom_list')

def sop_list(request):
    """SOP列表"""
    sop_queryset = production_record_scope(request.user, SOP).select_related('procedure', 'creator')
    page_obj, context = _get_paginated_queryset(
        request,
        sop_queryset,
        search_fields=['name', 'code', 'procedure__name', 'procedure__code'],
        default_order='-create_time'
    )
    summary = sop_queryset.aggregate(
        total=Count('id'),
        active_count=Count('id', filter=Q(status=True)),
        inactive_count=Count('id', filter=Q(status=False)),
        covered_procedure_count=Count('procedure', distinct=True),
    )
    context.update({
        'summary': summary,
    })
    return render(request, 'production/sop/list.html', context)


def sop_add(request):
    """添加SOP"""
    return _render_model_form(
        request,
        SOPForm,
        'production/sop/form.html',
        'production:sop_list',
        'SOP'
    )


def sop_edit(request, pk):
    """编辑SOP"""
    return _render_model_form(
        request,
        SOPForm,
        'production/sop/form.html',
        'production:sop_list',
        'SOP',
        model_class=SOP,
        pk=pk
    )


def sop_delete(request, pk):
    """删除SOP"""
    return _delete_model_object(request, SOP, pk, 'production:sop_list', 'SOP')


def sop_detail(request, pk):
    """SOP详情"""
    sop = production_object_or_404(request.user, SOP, pk=pk)
    return render(request, 'production/sop/detail.html', {'sop': sop})

def sop_copy(request, pk):
    """复制SOP"""
    sop = production_object_or_404(request.user, SOP, pk=pk)
    sop.pk = None
    sop.code = _build_copy_code(SOP, sop.code)
    sop.name = f'{sop.name}-副本'
    sop.status = True
    sop.save()
    _saved_feedback(request, 'SOP复制成功')
    return redirect('production:sop_list')


def process_route_list(request):
    """工艺路线列表"""
    return _render_paginated_list(
        request,
        production_route_scope(request.user).select_related('product').annotate(item_count=Count('processrouteitem')),
        'production/process_route/list.html',
        '工艺路线',
        search_fields=['name', 'code'],
        default_order='-create_time'
    )


def process_route_add(request):
    """添加工艺路线"""
    return _render_inline_form_page(
        request,
        ProcessRouteForm,
        ProcessRouteItemInlineFormSet,
        'production/process_route/form.html',
        'production:process_route_list',
        '工艺路线',
        after_save=_sync_process_route_metrics,
    )


def process_route_edit(request, pk):
    """编辑工艺路线"""
    return _render_inline_form_page(
        request,
        ProcessRouteForm,
        ProcessRouteItemInlineFormSet,
        'production/process_route/form.html',
        'production:process_route_list',
        '工艺路线',
        model_class=ProcessRoute,
        pk=pk,
        after_save=_sync_process_route_metrics,
    )


def process_route_delete(request, pk):
    """删除工艺路线"""
    return _delete_model_object(
        request, ProcessRoute, pk, 'production:process_route_list', '工艺路线')


def process_route_detail(request, pk):
    """工艺路线详情"""
    route = production_object_or_404(request.user, production_route_scope(request.user), pk=pk)
    items = route.processrouteitem_set.select_related('procedure').all().order_by('sequence')
    return render(request, 'production/process_route/detail.html',
                  {'route': route, 'items': items})


def process_route_copy(request, pk):
    """复制工艺路线"""
    route = production_object_or_404(request.user, production_route_scope(request.user), pk=pk)
    items = list(route.processrouteitem_set.all().order_by('sequence'))

    route.pk = None
    route.code = _build_copy_code(ProcessRoute, route.code)
    route.name = f'{route.name}-副本'
    route.status = 1
    route.save()

    for item in items:
        item.pk = None
        item.process_route = route
        item.save()

    _saved_feedback(request, '工艺路线复制成功')
    return redirect('production:process_route_list')
