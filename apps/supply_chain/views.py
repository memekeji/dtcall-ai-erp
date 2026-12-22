import json
from datetime import date
from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.files.storage import default_storage
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Exists, OuterRef, Q
from django.http import HttpResponseBadRequest, HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone

from apps.contract.models import Product, Supplier
from apps.inventory.models import Inventory, InventoryItem, PurchasePriceHistory
from apps.production.models import BOM, BOMItem, ProductionPlan
from apps.system.context_processors import get_permission_from_src

from .forms import (
    DemandForecastPlanForm,
    ForecastReviewForm,
    ForecastRunForm,
    OutsourceIssueOrderForm,
    OutsourceStatusForm,
    OutsourceSupplierForm,
    PRBatchApproveForm,
    PRQuickApproveForm,
    PRReviewEvaluateForm,
    PRReviewTaskForm,
    PriceReviewDocumentForm,
    PriceReviewAnalyzeForm,
    PriceReviewOrderForm,
    SamplePickupForm,
    SampleReceiptForm,
    SampleRequestForm,
)
from .models import (
    DemandForecastPlan,
    DemandForecastResult,
    DemandForecastSnapshot,
    MaterialPreparationReview,
    OutsourceIssueItem,
    OutsourceIssueOrder,
    OutsourceIssueStatusLog,
    PRReviewEvidence,
    PRReviewRule,
    PRReviewTask,
    PriceReviewDocument,
    PriceReviewConclusion,
    PriceReviewComponent,
    PriceReviewOrder,
    SamplePickupRecord,
    SampleReceipt,
    SampleRequest,
    SupplyChainEventLog,
)
from .services.event_service import log_supply_chain_event, send_supply_chain_notification
from .services.ai_services import supply_chain_ai
from .services.ai_insight_service import get_ai_insight
from .services.forecast_service import (
    build_forecast_trend_data,
    build_live_forecast_inputs,
    build_snapshot_payload,
    calculate_forecast_accuracy,
    calculate_recommended_preparation_quantity,
    calculate_safety_stock,
)
from .services.inventory_analysis_service import build_inventory_analysis_summary, build_inventory_deep_analysis
from .services.outsource_service import build_issue_item_payload, summarize_issue_order_status
from .services.price_review_service import (
    build_price_review_conclusion,
    build_price_review_report,
    compare_component_amounts,
    normalize_price_components,
    parse_price_review_document_text,
)
from .services.pr_review_service import evaluate_pr_payload
from .services.sample_service import (
    build_receipt_payload,
    get_sample_statistics,
    is_pickup_overdue,
)
from .access import supply_chain_scope
from .services.sequence_service import generate_business_code
from .services.source_service import (
    create_outsource_from_plan, eligible_production_plans, has_usable_plan_bom,
    source_sync_types, sync_supply_chain_sources,
)


PRICE_COMPONENT_FIELDS = [
    'material_cost',
    'process_cost',
    'labor_cost',
    'loss_cost',
    'package_cost',
    'logistics_cost',
    'profit_cost',
]

OUTSOURCE_STATUS_ACTIONS = {
    'start_picking': {
        'from_statuses': {OutsourceIssueOrder.STATUS_READY},
        'to_status': OutsourceIssueOrder.STATUS_PICKING,
        'message': '仓库开始备料',
    },
    'mark_issued': {
        'from_statuses': {OutsourceIssueOrder.STATUS_PICKING},
        'to_status': OutsourceIssueOrder.STATUS_ISSUED,
        'message': '仓库完成发料',
    },
    'notify_pickup': {
        'from_statuses': {OutsourceIssueOrder.STATUS_ISSUED},
        'to_status': OutsourceIssueOrder.STATUS_NOTIFIED,
        'message': '已完成内部领料通知',
    },
    'close_order': {
        'from_statuses': {OutsourceIssueOrder.STATUS_NOTIFIED},
        'to_status': OutsourceIssueOrder.STATUS_CLOSED,
        'message': '委外发料流程关闭',
    },
}
OUTSOURCE_PREPARATION_STATUSES = {
    OutsourceIssueOrder.STATUS_DRAFT, OutsourceIssueOrder.STATUS_SHORTAGE, OutsourceIssueOrder.STATUS_READY,
}


def _generate_serial(prefix, model, date_part=True):
    return generate_business_code(prefix)


def _risk_level_by_gap(predicted_quantity, recommended_quantity):
    predicted_quantity = Decimal(str(predicted_quantity or 0))
    recommended_quantity = Decimal(str(recommended_quantity or 0))
    if predicted_quantity <= 0:
        return 'low'
    ratio = recommended_quantity / predicted_quantity
    if ratio >= Decimal('0.50'):
        return 'high'
    if ratio >= Decimal('0.20'):
        return 'medium'
    return 'low'


def _price_history_from_text(raw_text):
    values = []
    for part in (raw_text or '').split(','):
        part = part.strip()
        if not part:
            continue
        values.append(Decimal(part))
    return values


def _decimal_from_ai(value, default):
    if value in (None, ''):
        return Decimal(str(default or 0))
    try:
        result = Decimal(str(value))
        if result.is_finite() and 0 <= result < Decimal('1000000000000'):
            return result
    except (InvalidOperation, ValueError):
        pass
    return Decimal(str(default or 0))


def _coerce_price_payload_from_document(document):
    payload = {}
    parsed_payload = getattr(document, 'parsed_payload', {}) or {}
    for field_name in PRICE_COMPONENT_FIELDS:
        value = parsed_payload.get(field_name)
        if value in (None, ''):
            continue
        payload[field_name] = Decimal(str(value))
    return payload


def _build_outsource_inventory_lookup(material_codes, user):
    from apps.inventory.access import inventory_scope

    inventory_lookup = {}
    inventory_rows = inventory_scope(
        user,
        Inventory.objects.select_related('item').filter(
            item__code__in=material_codes, item__status=1),
    )
    inventory_items = {row.item_id: row.item for row in inventory_rows}
    for item in inventory_items.values():
        inventory_lookup[item.code] = {
            'available_quantity': Decimal('0'),
            'specification': item.specification,
            'unit': item.unit,
            'id': item.pk,
        }
    for item_code, available in inventory_rows.values_list(
            'item__code', 'available_quantity'):
        inventory_lookup[item_code]['available_quantity'] += max(available, Decimal('0'))
    return inventory_lookup


def _get_batch_approvable_pr_tasks(user):
    return supply_chain_scope(user, PRReviewTask.objects.filter(
        status__in=[PRReviewTask.STATUS_AUTO_APPROVED, PRReviewTask.STATUS_RULE_MATCHED],
        recommended_action__in=[PRReviewRule.ACTION_APPROVE, PRReviewRule.ACTION_URGENT],
    ).select_related('created_by', 'reviewer'))


def _paginate_queryset(request, queryset, per_page=10):
    paginator = Paginator(queryset, per_page)
    return paginator.get_page(request.GET.get('page') or 1)


def _get_object_events(object_type, object_id, limit=20):
    return SupplyChainEventLog.objects.filter(
        object_type=object_type,
        object_id=object_id,
    ).select_related('operator')[:limit]


def _source_url(user, source_type, source_id):
    if not source_id:
        return ''
    routes = {
        'production_plan': 'production:production_plan_detail',
        'material_request': 'production:material_request_detail',
        'purchase_order': 'inventory:purchase_order_detail',
    }
    route_name = routes.get(source_type)
    if not route_name:
        return ''
    url = reverse(route_name, args=[source_id])
    permissions = get_permission_from_src(url)
    permissions = (permissions,) if isinstance(permissions, str) else permissions or ()
    return url if user.is_superuser or any(user.has_perm(code if '.' in code else f'user.{code}') for code in permissions) else ''


def _source_snapshot_rows(snapshot):
    field_labels = {
        'code': '来源单号',
        'quantity': '需求数量',
        'required_date': '需求日期',
        'request_date': '申请日期',
        'material_name': '物料名称',
        'material_code': '物料编码',
        'order_type': '订单类型',
        'is_urgent': '是否紧急',
        'lead_time_days': '采购提前期（天）',
        'suggested_release_date': '建议下达日期',
        'production_plan_code': '生产计划',
        'purchase_order_code': '采购订单',
    }
    return [
        {
            'label': field_labels.get(str(key), str(key).replace('_', ' ')),
            'value': value,
        }
        for key, value in (snapshot or {}).items()
    ]


def _build_supply_chain_source_summary(user, inventory_summary=None):
    from apps.inventory.access import inventory_scope
    from apps.production.access import production_bom_scope, production_plan_scope
    from apps.system.middleware.data_permission_middleware import DataScopeFilter

    visible_products = DataScopeFilter.filter_by_data_owner(
        user, Product.objects.all(), owner_field='admin_id')

    return {
        'source_product_count': visible_products.count(),
        'source_supplier_count': Supplier.objects.filter(is_active=True).count(),
        'source_inventory_item_count': InventoryItem.objects.filter(
            pk__in=inventory_scope(user).values('item_id')).distinct().count(),
        'source_production_plan_count': production_plan_scope(user).count(),
        'source_bom_count': production_bom_scope(user).count(),
        'source_inventory_risk_count': sum(inventory_summary[key] for key in ('high_risk_count', 'medium_risk_count')) if inventory_summary else 0,
    }


@login_required
def dashboard(request):
    inventory_summary = build_inventory_analysis_summary(request.user)
    dashboard_insight = get_ai_insight('dashboard', 'inventory_overview', user=request.user)
    forecasts = supply_chain_scope(request.user, DemandForecastPlan.objects.all())
    preparation_reviews = supply_chain_scope(request.user, MaterialPreparationReview.objects.all())
    outsource_orders = supply_chain_scope(request.user, OutsourceIssueOrder.objects.all())
    pr_tasks = supply_chain_scope(request.user, PRReviewTask.objects.all())
    price_reviews = supply_chain_scope(request.user, PriceReviewOrder.objects.all())
    samples = supply_chain_scope(request.user, SampleRequest.objects.all())
    context = {
        'page_title': '供应链智能驾驶舱',
        'forecast_count': forecasts.count(),
        'forecast_pending_reviews': preparation_reviews.filter(status='pending').count(),
        'outsource_shortage_count': outsource_orders.filter(status='shortage').count(),
        'pr_manual_review_count': pr_tasks.filter(status='manual_review').count(),
        'price_exception_count': price_reviews.filter(conclusion__result='exception').count(),
        'sample_pending_pickup_count': samples.filter(status='pickup_pending').count(),
        'inventory_summary': inventory_summary,
        'recent_forecasts': forecasts.order_by('-create_time')[:5],
        'recent_samples': samples.order_by('-create_time')[:5],
        'recent_pr_tasks': pr_tasks.order_by('-create_time')[:5],
        'has_forecast_history': DemandForecastResult.objects.filter(
            forecast_plan_id__in=forecasts.values('pk')).exists(),
        'ai_dashboard_summary': dashboard_insight.content if dashboard_insight else '',
        'ai_dashboard_insight': dashboard_insight,
    }
    context.update(_build_supply_chain_source_summary(request.user, inventory_summary))
    context['can_sync_sources'] = bool(source_sync_types(request.user))
    return render(request, 'supply_chain/dashboard.html', context)


@login_required
def inventory_analysis(request):
    inventory_summary = build_inventory_analysis_summary(request.user)
    deep_analysis = build_inventory_deep_analysis(request.user)
    top_risk_items = [
        f"{row['item'].name}:{row['status']}"
        for row in inventory_summary.get('risk_rows', [])
        if row.get('risk_level') in {'high', 'medium'}
    ][:5]
    inventory_insight = get_ai_insight('inventory', 'inventory_overview', user=request.user)
    context = {
        'page_title': '库存智能分析',
        'ai_inventory_summary': inventory_insight.content if inventory_insight else '',
        'ai_inventory_insight': inventory_insight,
        **inventory_summary,
    }
    context.update(deep_analysis)
    return render(request, 'supply_chain/inventory_analysis.html', context)


@login_required
def forecast_list(request):
    search = (request.GET.get('search') or '').strip()
    status = (request.GET.get('status') or '').strip()
    plans = supply_chain_scope(
        request.user,
        DemandForecastPlan.objects.select_related('product').prefetch_related('results__reviews'))
    if search:
        plans = plans.filter(
            Q(code__icontains=search) |
            Q(name__icontains=search) |
            Q(product__name__icontains=search)
        )
    if status:
        plans = plans.filter(status=status)
    page_obj = _paginate_queryset(request, plans, per_page=8)
    context = {
        'page_title': '需求预测与备料评审',
        'plans': page_obj,
        'page_obj': page_obj,
        'search': search,
        'status': status,
        'status_choices': DemandForecastPlan.STATUS_CHOICES,
        'total_count': plans.count(),
        'reviewing_count': plans.filter(status=DemandForecastPlan.STATUS_REVIEWING).count(),
        'approved_count': plans.filter(status=DemandForecastPlan.STATUS_APPROVED).count(),
    }
    context.update(_build_supply_chain_source_summary(request.user))
    return render(request, 'supply_chain/forecast_list.html', context)


@login_required
def forecast_create(request):
    if request.method == 'POST':
        form = DemandForecastPlanForm(request.POST)
        if form.is_valid():
            plan = form.save(commit=False)
            plan.code = _generate_serial('DFP', DemandForecastPlan)
            plan.created_by = request.user
            plan.save()
            messages.success(request, '预测计划已创建')
            return redirect('supply_chain:forecast_list')
    else:
        form = DemandForecastPlanForm()

    return render(request, 'supply_chain/forecast_form.html', {
        'page_title': '新建预测计划',
        'form': form,
    })


@login_required
def forecast_detail(request, pk):
    plan = get_object_or_404(
        supply_chain_scope(request.user,
            DemandForecastPlan.objects.select_related('product', 'created_by').prefetch_related(
                'snapshots', 'results__reviews',
            )),
        pk=pk,
    )
    latest_result = plan.results.order_by('-create_time').first()
    latest_review = latest_result.reviews.order_by('-create_time').first() if latest_result else None
    context = {
        'page_title': '预测业务工作台',
        'plan': plan,
        'latest_result': latest_result,
        'latest_review': latest_review,
        'live_inputs': build_live_forecast_inputs(plan, user=request.user),
        'snapshots': plan.snapshots.order_by('-create_time')[:10],
        'results': plan.results.prefetch_related('reviews').order_by('-create_time')[:10],
        'events': _get_object_events('demand_forecast_plan', plan.id),
        'source_url': _source_url(request.user, plan.source_type, plan.source_id),
    }
    return render(request, 'supply_chain/forecast_detail.html', context)


@login_required
def forecast_run(request, pk):
    plan = get_object_or_404(
        supply_chain_scope(request.user, DemandForecastPlan.objects.all()), pk=pk)
    if request.method != 'POST':
        return redirect('supply_chain:forecast_detail', pk=pk)
    allowed_statuses = {
        DemandForecastPlan.STATUS_DRAFT,
        DemandForecastPlan.STATUS_GENERATED,
        DemandForecastPlan.STATUS_REJECTED,
    }
    if plan.status not in allowed_statuses:
        messages.error(request, '当前预测计划已结束，不能重复生成预测结果')
        return redirect('supply_chain:forecast_detail', pk=pk)

    form = ForecastRunForm(request.POST)
    if not form.is_valid():
        messages.error(request, '预测参数不完整')
        return redirect('supply_chain:forecast_detail', pk=pk)

    with transaction.atomic():
        plan = supply_chain_scope(
            request.user, DemandForecastPlan.objects.select_for_update()).get(pk=pk)
        if plan.status not in allowed_statuses:
            messages.error(request, '预测计划状态已变化，请刷新页面后重试')
            return redirect('supply_chain:forecast_detail', pk=pk)
        live_inputs = build_live_forecast_inputs(plan, user=request.user)
        payload = build_snapshot_payload(
            shipped_quantity=live_inputs['shipped_quantity'],
            inventory_quantity=live_inputs['inventory_quantity'],
            wip_quantity=live_inputs['wip_quantity'],
            inbound_quantity=live_inputs['inbound_quantity'],
            prepared_quantity=live_inputs['prepared_quantity'],
            manual_adjustment=form.cleaned_data['manual_adjustment'],
        )
        snapshot = DemandForecastSnapshot.objects.create(
            forecast_plan=plan,
            product=plan.product,
            shipped_quantity=payload['shipped_quantity'],
            inventory_quantity=payload['inventory_quantity'],
            wip_quantity=payload['wip_quantity'],
            inbound_quantity=payload['inbound_quantity'],
            prepared_quantity=payload['prepared_quantity'],
            manual_adjustment=payload['manual_adjustment'],
            notes=live_inputs['source_note'],
        )
        safety_stock = calculate_safety_stock(live_inputs['avg_daily_demand'])
        rule_recommended_quantity = calculate_recommended_preparation_quantity(
            predicted_quantity=live_inputs['predicted_quantity'],
            safety_stock=safety_stock,
            inventory_quantity=payload['inventory_quantity'],
            wip_quantity=payload['wip_quantity'],
            inbound_quantity=payload['inbound_quantity'],
            prepared_quantity=payload['prepared_quantity'],
            manual_adjustment=payload['manual_adjustment'],
        )
        history_results = list(
            supply_chain_scope(request.user, DemandForecastResult.objects.filter(
                forecast_plan__product_id=plan.product_id,
            )).order_by('-create_time')[:6]
        )
        ai_forecast = supply_chain_ai.generate_forecast(
            product_name=str(plan.product or plan.name),
            historical_demand=[item.predicted_quantity for item in history_results],
            inventory_quantity=payload['inventory_quantity'],
            wip_quantity=payload['wip_quantity'],
            safety_stock=safety_stock,
        )
        predicted_quantity = _decimal_from_ai(
            ai_forecast.get('predicted_quantity'),
            live_inputs['predicted_quantity'],
        )
        recommended_quantity = _decimal_from_ai(
            ai_forecast.get('recommended_quantity'),
            rule_recommended_quantity,
        )
        actual_quantity = form.cleaned_data.get('actual_quantity')
        confidence = (
            calculate_forecast_accuracy(predicted_quantity, actual_quantity)
            if actual_quantity is not None else min(_decimal_from_ai(ai_forecast.get('confidence'), '80.00'), Decimal('100'))
        )
        result = DemandForecastResult.objects.create(
            forecast_plan=plan,
            predicted_quantity=predicted_quantity,
            safety_stock=safety_stock,
            recommended_quantity=recommended_quantity,
            confidence=confidence,
            risk_level=ai_forecast.get('risk_level') or _risk_level_by_gap(
                predicted_quantity,
                recommended_quantity,
            ),
            summary=ai_forecast.get('summary') or f'基于出货、库存、在制、在途与备料生成建议备料量 {recommended_quantity}',
        )
        MaterialPreparationReview.objects.create(
            forecast_result=result,
            code=_generate_serial('MPR', MaterialPreparationReview),
        )
        plan.status = DemandForecastPlan.STATUS_REVIEWING
        plan.save(update_fields=['status', 'update_time'])

    log_supply_chain_event(
        event_type='forecast_generated',
        title=f'预测计划 {plan.code} 已生成结果',
        object_type='demand_forecast_plan',
        object_id=plan.id,
        payload={
            'snapshot_id': snapshot.id,
            'result_id': result.id,
            'recommended_quantity': str(result.recommended_quantity),
        },
        operator=request.user,
    )
    send_supply_chain_notification(
        title=f'预测已生成: {plan.name}',
        content=f'建议备料量 {result.recommended_quantity}，请进入备料评审。',
        user_ids=[plan.created_by_id] if plan.created_by_id else [],
        related_object_type='demand_forecast_plan',
        related_object_id=plan.id,
        action_url=reverse('supply_chain:forecast_detail', args=[plan.id]),
        sender=request.user,
    )
    messages.success(request, '预测结果已生成')
    return redirect('supply_chain:forecast_detail', pk=plan.id)


@login_required
def forecast_review(request, pk):
    review = get_object_or_404(
        supply_chain_scope(request.user,
            MaterialPreparationReview.objects.select_related('forecast_result__forecast_plan')),
        pk=pk,
    )
    plan_id = review.forecast_result.forecast_plan_id
    if request.method != 'POST':
        return redirect('supply_chain:forecast_detail', pk=plan_id)

    form = ForecastReviewForm(request.POST)
    if not form.is_valid():
        messages.error(request, '评审参数无效')
        return redirect('supply_chain:forecast_detail', pk=plan_id)
    decision = form.cleaned_data['decision']
    with transaction.atomic():
        review = supply_chain_scope(request.user,
            MaterialPreparationReview.objects.select_for_update().select_related(
                'forecast_result__forecast_plan',
            )).get(pk=pk)
        if review.status != MaterialPreparationReview.STATUS_PENDING:
            messages.error(request, '当前评审单已处理，请勿重复提交')
            return redirect('supply_chain:forecast_detail', pk=plan_id)
        plan = supply_chain_scope(request.user, DemandForecastPlan.objects.select_for_update()).get(
            pk=review.forecast_result.forecast_plan_id,
        )
        review.status = (
            MaterialPreparationReview.STATUS_APPROVED
            if decision == 'approve'
            else MaterialPreparationReview.STATUS_REJECTED
        )
        review.comment = form.cleaned_data['comment']
        review.reviewer = request.user
        review.save(update_fields=['status', 'comment', 'reviewer', 'update_time'])
        plan.status = (
            DemandForecastPlan.STATUS_APPROVED
            if decision == 'approve'
            else DemandForecastPlan.STATUS_REJECTED
        )
        plan.save(update_fields=['status', 'update_time'])

    log_supply_chain_event(
        event_type='forecast_reviewed',
        title=f'备料评审 {review.code} 已{review.get_status_display()}',
        object_type='material_preparation_review',
        object_id=review.id,
        payload={'decision': decision, 'comment': review.comment},
        operator=request.user,
    )
    notify_ids = [user_id for user_id in {plan.created_by_id, review.reviewer_id} if user_id]
    if notify_ids:
        send_supply_chain_notification(
            title=f'备料评审完成: {review.code}',
            content=f'评审结果：{review.get_status_display()}',
            user_ids=notify_ids,
            related_object_type='material_preparation_review',
            related_object_id=review.id,
            action_url=reverse('supply_chain:forecast_detail', args=[plan.id]),
            sender=request.user,
            priority=2 if decision == 'approve' else 3,
        )
    messages.success(request, '备料评审已完成')
    return redirect('supply_chain:forecast_detail', pk=plan.id)


@login_required
def outsource_list(request):
    search = (request.GET.get('search') or '').strip()
    status = (request.GET.get('status') or '').strip()
    orders = supply_chain_scope(request.user,
        OutsourceIssueOrder.objects.select_related('product', 'supplier', 'production_plan').prefetch_related('items'))
    if search:
        orders = orders.filter(
            Q(code__icontains=search) |
            Q(product__name__icontains=search) |
            Q(supplier__name__icontains=search) |
            Q(production_plan__code__icontains=search)
        )
    if status:
        orders = orders.filter(status=status)
    page_obj = _paginate_queryset(request, orders, per_page=8)
    context = {
        'page_title': '委外发料齐套',
        'orders': page_obj,
        'page_obj': page_obj,
        'search': search,
        'status': status,
        'status_choices': OutsourceIssueOrder.STATUS_CHOICES,
        'total_count': orders.count(),
        'shortage_count': orders.filter(status=OutsourceIssueOrder.STATUS_SHORTAGE).count(),
        'ready_count': orders.filter(status=OutsourceIssueOrder.STATUS_READY).count(),
    }
    context.update(_build_supply_chain_source_summary(request.user))
    return render(request, 'supply_chain/outsource_list.html', context)


@login_required
def outsource_create(request):
    if request.method == 'POST':
        form = OutsourceIssueOrderForm(request.POST, user=request.user)
        if form.is_valid() and form.cleaned_data['production_plan']:
            with transaction.atomic():
                plan = eligible_production_plans(request.user).select_for_update().filter(
                    pk=form.cleaned_data['production_plan'].pk).first()
                if not plan or not has_usable_plan_bom(plan) or plan.product_id != form.cleaned_data['product'].pk:
                    form.add_error('production_plan', '请选择产品一致且绑定有效BOM的生产计划')
                else:
                    order, created = create_outsource_from_plan(plan, request.user, supplier=form.cleaned_data['supplier'], quantity=form.cleaned_data['quantity'])
                    if not created:
                        messages.info(request, '该生产计划已有委外发料单，未重复创建')
                    return redirect('supply_chain:outsource_detail', pk=order.pk)
        elif form.is_valid():
            order = form.save(commit=False)
            order.code = _generate_serial('OIO', OutsourceIssueOrder)
            order.created_by = request.user
            order.save()
            OutsourceIssueStatusLog.objects.create(
                issue_order=order,
                from_status='',
                to_status=order.status,
                message='委外发料单已创建',
                operator=request.user,
            )
            messages.success(request, '委外发料单已创建')
            return redirect('supply_chain:outsource_list')
    else:
        form = OutsourceIssueOrderForm(user=request.user)
    return render(request, 'supply_chain/outsource_form.html', {
        'page_title': '新建委外发料单',
        'form': form,
    })


@login_required
def outsource_detail(request, pk):
    order = get_object_or_404(
        supply_chain_scope(request.user, OutsourceIssueOrder.objects.select_related(
            'product', 'supplier', 'production_plan__bom', 'created_by',
        ).prefetch_related('items__inventory_item', 'status_logs')),
        pk=pk,
    )
    items = list(order.items.all())
    status_labels = dict(OutsourceIssueOrder.STATUS_CHOICES)
    status_logs = list(order.status_logs.all())
    for status_log in status_logs:
        status_log.status_label = status_labels.get(status_log.to_status, status_log.to_status)
    context = {
        'page_title': '委外发料工作台',
        'order': order,
        'items': items,
        'shortage_count': sum(
            item.status == OutsourceIssueItem.STATUS_SHORTAGE for item in items
        ),
        'mismatch_count': sum(
            item.status == OutsourceIssueItem.STATUS_SPEC_MISMATCH for item in items
        ),
        'status_logs': status_logs,
        'events': _get_object_events('outsource_issue_order', order.id),
        'source_url': _source_url(request.user, 'production_plan', order.production_plan_id),
    }
    if order.status in OUTSOURCE_PREPARATION_STATUSES and request.user.has_perm('user.change_supply_chain_outsource'):
        context['supplier_form'] = OutsourceSupplierForm(initial={'supplier': order.supplier_id})
    return render(request, 'supply_chain/outsource_detail.html', context)


@login_required
def outsource_check(request, pk):
    if request.method != 'POST':
        return redirect('supply_chain:outsource_detail', pk=pk)
    with transaction.atomic():
        return _check_outsource_order(request, get_object_or_404(
            supply_chain_scope(request.user, OutsourceIssueOrder.objects.select_for_update()), pk=pk))


def _check_outsource_order(request, order):
    pk = order.pk
    if order.status not in OUTSOURCE_PREPARATION_STATUSES:
        messages.error(request, '当前状态不允许重新执行齐套校验')
        return redirect('supply_chain:outsource_detail', pk=pk)

    bom = getattr(order.production_plan, 'bom', None)
    if bom is None and not order.production_plan_id and order.product_id:
        from apps.production.access import production_bom_scope

        candidates = list(production_bom_scope(request.user).filter(
            product=order.product, status=True).order_by('pk')[:2])
        bom = candidates[0] if len(candidates) == 1 else None
    if bom is None or not bom.status or bom.product_id not in (None, order.product_id):
        messages.error(request, '未找到可用BOM，无法执行齐套校验')
        return redirect('supply_chain:outsource_detail', pk=pk)

    lines = list(bom.items.order_by('pk'))
    if not lines or any(not line.material_code.strip() or line.quantity <= 0 for line in lines):
        messages.error(request, 'BOM缺少有效物料明细，请核对物料编码和用量')
        return redirect('supply_chain:outsource_detail', pk=pk)
    inventory_lookup = _build_outsource_inventory_lookup(
        {line.material_code for line in lines}, request.user)

    with transaction.atomic():
        order.status = OutsourceIssueOrder.STATUS_CHECKING
        order.save(update_fields=['status', 'update_time'])
        order.items.all().delete()

        item_payloads = []
        for bom_item in lines:
            payload = build_issue_item_payload(
                bom_item={
                    'material_name': bom_item.material_name,
                    'material_code': bom_item.material_code,
                    'specification': bom_item.specification,
                    'quantity': bom_item.quantity,
                    'unit': bom_item.unit,
                },
                plan_quantity=order.quantity,
                inventory_lookup=inventory_lookup,
            )
            item_payloads.append(payload)
            inventory = inventory_lookup.get(bom_item.material_code)
            if inventory and payload['status'] != OutsourceIssueItem.STATUS_SPEC_MISMATCH:
                inventory['available_quantity'] = max(inventory['available_quantity'] - payload['required_quantity'], Decimal('0'))
            OutsourceIssueItem.objects.create(
                issue_order=order,
                bom_item=bom_item,
                inventory_item_id=inventory['id'] if inventory else None,
                material_name=payload['material_name'],
                material_code=payload['material_code'],
                specification=payload['specification'],
                required_quantity=payload['required_quantity'],
                available_quantity=payload['available_quantity'],
                status=payload['status'],
                remark='系统自动齐套校验',
            )

        new_status = summarize_issue_order_status(item_payloads)
        shortage_details = [
            f"{item['material_name']}缺口{item['shortage_quantity']}"
            for item in item_payloads
            if item.get('status') in {'shortage', 'spec_mismatch'}
        ]
        ai_advice = supply_chain_ai.outsource_completeness_advice(
            order_code=order.code,
            total_items=len(item_payloads),
            shortage_count=len(shortage_details),
            shortage_details=shortage_details,
        )
        order.status = new_status
        order.save(update_fields=['status', 'update_time'])
        OutsourceIssueStatusLog.objects.create(
            issue_order=order,
            from_status=OutsourceIssueOrder.STATUS_CHECKING,
            to_status=new_status,
            message=ai_advice or '系统完成齐套校验',
            operator=request.user,
        )

    log_supply_chain_event(
        event_type='outsource_checked',
        title=f'委外发料单 {order.code} 完成齐套校验',
        object_type='outsource_issue_order',
        object_id=order.id,
        payload={'status': new_status, 'item_count': len(item_payloads)},
        operator=request.user,
    )
    if order.created_by_id:
        message_text = '存在缺料，请采购提前跟进' if new_status == 'shortage' else '物料齐套，可推进仓库备料'
        send_supply_chain_notification(
            title=f'委外发料校验完成: {order.code}',
            content=message_text,
            user_ids=[order.created_by_id],
            related_object_type='outsource_issue_order',
            related_object_id=order.id,
            action_url=reverse('supply_chain:outsource_detail', args=[order.id]),
            sender=request.user,
        )
    messages.success(request, '委外发料齐套校验完成')
    return redirect('supply_chain:outsource_detail', pk=order.id)


@login_required
def outsource_status_update(request, pk):
    order = get_object_or_404(
        supply_chain_scope(request.user, OutsourceIssueOrder.objects.all()), pk=pk)
    if request.method != 'POST':
        return redirect('supply_chain:outsource_detail', pk=pk)

    if request.POST.get('action') == 'update_supplier':
        form = OutsourceSupplierForm(request.POST)
        with transaction.atomic():
            order = get_object_or_404(
                supply_chain_scope(request.user, OutsourceIssueOrder.objects.select_for_update()), pk=pk)
            if order.status not in OUTSOURCE_PREPARATION_STATUSES:
                messages.error(request, '开始备料后不能变更委外供应商')
            elif not form.is_valid():
                messages.error(request, '请选择启用的供应商')
            else:
                supplier = form.cleaned_data['supplier']
                if supplier.pk != order.supplier_id:
                    previous_id = order.supplier_id
                    order.supplier = supplier
                    order.save(update_fields=['supplier', 'update_time'])
                    OutsourceIssueStatusLog.objects.create(
                        issue_order=order, from_status=order.status, to_status=order.status,
                        message=f'更新供应商：{supplier.name}', operator=request.user,
                    )
                    log_supply_chain_event(
                        event_type='outsource_supplier_updated', title=f'委外发料单 {order.code} 更新供应商',
                        object_type='outsource_issue_order', object_id=pk,
                        payload={'previous_supplier_id': previous_id, 'supplier_id': supplier.pk}, operator=request.user,
                    )
                messages.success(request, '供应商已保存')
        return redirect('supply_chain:outsource_detail', pk=pk)

    form = OutsourceStatusForm(request.POST)
    if not form.is_valid():
        messages.error(request, '状态流转参数无效')
        return redirect('supply_chain:outsource_detail', pk=pk)

    action = form.cleaned_data['action']
    transition = OUTSOURCE_STATUS_ACTIONS[action]
    with transaction.atomic():
        order = supply_chain_scope(
            request.user, OutsourceIssueOrder.objects.select_for_update()).get(pk=pk)
        if order.status not in transition['from_statuses']:
            messages.error(request, f'当前状态 {order.get_status_display()} 不允许执行该动作')
            return redirect('supply_chain:outsource_detail', pk=pk)
        new_status = transition['to_status']
        message_text = transition['message']
        previous_status = order.status
        order.status = new_status
        order.save(update_fields=['status', 'update_time'])
        OutsourceIssueStatusLog.objects.create(
            issue_order=order,
            from_status=previous_status,
            to_status=new_status,
            message=message_text,
            operator=request.user,
        )

    log_supply_chain_event(
        event_type='outsource_status_updated',
        title=f'委外发料单 {order.code} 状态更新为 {order.get_status_display()}',
        object_type='outsource_issue_order',
        object_id=order.id,
        payload={'action': action, 'from_status': previous_status, 'to_status': new_status},
        operator=request.user,
    )
    if order.created_by_id:
        send_supply_chain_notification(
            title=f'委外发料状态更新: {order.code}',
            content=message_text,
            user_ids=[order.created_by_id],
            related_object_type='outsource_issue_order',
            related_object_id=order.id,
            action_url=reverse('supply_chain:outsource_detail', args=[order.id]),
            sender=request.user,
            priority=2,
        )
    messages.success(request, '委外发料状态已更新')
    return redirect('supply_chain:outsource_detail', pk=order.id)


@login_required
def pr_review_list(request):
    search = (request.GET.get('search') or '').strip()
    status = (request.GET.get('status') or '').strip()
    abnormal = (request.GET.get('abnormal') or '').strip()
    tasks = supply_chain_scope(request.user,
        PRReviewTask.objects.prefetch_related('matched_rules'))
    if search:
        tasks = tasks.filter(
            Q(code__icontains=search) |
            Q(title__icontains=search) |
            Q(source_code__icontains=search)
        )
    if status:
        tasks = tasks.filter(status=status)
    if abnormal == '1':
        tasks = tasks.filter(is_abnormal=True)
    elif abnormal == '0':
        tasks = tasks.filter(is_abnormal=False)
    page_obj = _paginate_queryset(request, tasks, per_page=10)
    context = {
        'page_title': 'PR 智能审核',
        'tasks': page_obj,
        'page_obj': page_obj,
        'search': search,
        'status': status,
        'abnormal': abnormal,
        'status_choices': PRReviewTask.STATUS_CHOICES,
        'rules': PRReviewRule.objects.filter(is_active=True).order_by('priority'),
        'total_count': tasks.count(),
        'manual_review_count': tasks.filter(status=PRReviewTask.STATUS_MANUAL_REVIEW).count(),
        'batch_ready_count': _get_batch_approvable_pr_tasks(request.user).count(),
    }
    context.update(_build_supply_chain_source_summary(request.user))
    return render(request, 'supply_chain/pr_review_list.html', context)


@login_required
def pr_review_create(request):
    if request.method == 'POST':
        form = PRReviewTaskForm(request.POST)
        if form.is_valid():
            task = form.save(commit=False)
            task.code = _generate_serial('PRR', PRReviewTask)
            task.created_by = request.user
            task.save()
            messages.success(request, 'PR 审核任务已创建')
            return redirect('supply_chain:pr_review_list')
    else:
        form = PRReviewTaskForm()
    return render(request, 'supply_chain/pr_review_form.html', {
        'page_title': '新建 PR 审核任务',
        'form': form,
    })


@login_required
def pr_review_detail(request, pk):
    task = get_object_or_404(
        supply_chain_scope(request.user,
            PRReviewTask.objects.select_related('created_by', 'reviewer').prefetch_related(
            'matched_rules', 'evidence_items__rule',
        )),
        pk=pk,
    )
    action_labels = dict(PRReviewRule.ACTION_CHOICES)
    evidence_rows = []
    for evidence_item in task.evidence_items.all():
        evidence_rows.append({
            'label': evidence_item.label,
            'value': action_labels.get(evidence_item.value, evidence_item.value),
        })
    context = {
        'page_title': 'PR审核工作台',
        'task': task,
        'recommended_action_label': action_labels.get(
            task.recommended_action,
            '待识别',
        ),
        'evidence_rows': evidence_rows,
        'source_snapshot_rows': _source_snapshot_rows(task.source_snapshot),
        'events': _get_object_events('pr_review_task', task.id),
        'source_url': _source_url(request.user, task.source_type, task.source_id),
    }
    return render(request, 'supply_chain/pr_review_detail.html', context)


@login_required
def pr_review_evaluate(request, pk):
    task = get_object_or_404(
        supply_chain_scope(request.user, PRReviewTask.objects.all()), pk=pk)
    if request.method != 'POST':
        return redirect('supply_chain:pr_review_detail', pk=pk)

    form = PRReviewEvaluateForm(request.POST)
    if not form.is_valid():
        messages.error(request, 'PR 审核载荷无效')
        return redirect('supply_chain:pr_review_detail', pk=pk)

    payload = form.build_payload()
    rules = list(PRReviewRule.objects.filter(is_active=True).order_by('priority').values(
        'id',
        'code',
        'name',
        'condition_json',
        'recommended_action',
        'priority',
    ))
    result = evaluate_pr_payload(payload=payload, rules=rules)
    ai_result = supply_chain_ai.evaluate_pr(
        scenario=form.cleaned_data.get('scenario') or payload.get('scenario') or task.source_type or task.title,
        order_type=payload.get('order_type') or task.source_type,
        is_urgent=bool(payload.get('is_urgent')),
        lt_shortage=bool(payload.get('lt_shortage')),
        tail_order=bool(payload.get('tail_order')),
        npi_trial=bool(payload.get('npi_trial')),
        rework_order=bool(payload.get('rework_order')),
    )
    ai_action = ai_result.get('recommended_action')
    if ai_action in {'approve', 'urgent_approve', 'manual_review', 'filter'}:
        result['recommended_action'] = ai_action
        result['is_abnormal'] = bool(ai_result.get('is_abnormal', result['is_abnormal']))
    result['evidence']['ai_result'] = ai_result

    with transaction.atomic():
        task.is_abnormal = result['is_abnormal']
        task.recommended_action = result['recommended_action']
        task.evidence = result['evidence']
        if result['recommended_action'] == 'manual_review':
            task.status = PRReviewTask.STATUS_MANUAL_REVIEW
        elif result['recommended_action'] in {'approve', 'urgent_approve'}:
            task.status = PRReviewTask.STATUS_AUTO_APPROVED
        elif result['recommended_action'] == 'filter':
            task.status = PRReviewTask.STATUS_REJECTED
        else:
            task.status = PRReviewTask.STATUS_PENDING
        task.save()
        task.matched_rules.set([rule['id'] for rule in result['matched_rules']])
        task.evidence_items.all().delete()
        if result['matched_rules']:
            for rule in result['matched_rules']:
                PRReviewEvidence.objects.create(
                    review_task=task,
                    rule_id=rule.get('id'),
                    label=f'命中规则 {rule.get("code")}',
                    value=rule.get('name', ''),
                )
        else:
            PRReviewEvidence.objects.create(
                review_task=task,
                label='规则识别',
                value='未命中规则',
            )
        PRReviewEvidence.objects.create(
            review_task=task,
            label='建议动作',
            value=result['recommended_action'] or 'pending',
        )

    log_supply_chain_event(
        event_type='pr_review_evaluated',
        title=f'PR 审核任务 {task.code} 已完成识别',
        object_type='pr_review_task',
        object_id=task.id,
        payload=result,
        operator=request.user,
    )
    notify_ids = [user_id for user_id in [task.created_by_id, task.reviewer_id] if user_id]
    if result['is_abnormal']:
        send_supply_chain_notification(
            title=f'PR 异常待复核: {task.title}',
            content='系统识别为异常 PR，请尽快人工复核。',
            user_ids=notify_ids,
            related_object_type='pr_review_task',
            related_object_id=task.id,
            action_url=reverse('supply_chain:pr_review_detail', args=[task.id]),
            sender=request.user,
            priority=3,
        )
    messages.success(request, 'PR 智能审核已完成')
    return redirect('supply_chain:pr_review_detail', pk=task.id)


@login_required
def pr_review_approve(request, pk):
    task = get_object_or_404(
        supply_chain_scope(request.user, PRReviewTask.objects.all()), pk=pk)
    if request.method != 'POST':
        return redirect('supply_chain:pr_review_detail', pk=pk)

    form = PRQuickApproveForm(request.POST)
    if not form.is_valid():
        messages.error(request, '审批备注无效')
        return redirect('supply_chain:pr_review_detail', pk=pk)
    with transaction.atomic():
        task = supply_chain_scope(
            request.user, PRReviewTask.objects.select_for_update()).get(pk=pk)
        if task.status in {PRReviewTask.STATUS_DONE, PRReviewTask.STATUS_REJECTED}:
            messages.error(request, '当前任务已处理，不能重复审批')
            return redirect('supply_chain:pr_review_detail', pk=pk)
        task.status = PRReviewTask.STATUS_DONE
        task.reviewer = request.user
        if not task.recommended_action:
            task.recommended_action = 'approve'
        task.save(update_fields=['status', 'reviewer', 'recommended_action', 'update_time'])
        note = form.cleaned_data['note']
        if note:
            PRReviewEvidence.objects.create(
                review_task=task,
                label='审批备注',
                value=note,
            )

    log_supply_chain_event(
        event_type='pr_review_approved',
        title=f'PR 审核任务 {task.code} 已一键审批',
        object_type='pr_review_task',
        object_id=task.id,
        payload={'recommended_action': task.recommended_action, 'note': form.cleaned_data['note']},
        operator=request.user,
    )
    notify_ids = [user_id for user_id in {task.created_by_id, task.reviewer_id} if user_id]
    if notify_ids:
        send_supply_chain_notification(
            title=f'PR 已审批: {task.title}',
            content='系统已完成一键审批放行。',
            user_ids=notify_ids,
            related_object_type='pr_review_task',
            related_object_id=task.id,
            action_url=reverse('supply_chain:pr_review_detail', args=[task.id]),
            sender=request.user,
            priority=2,
        )
    messages.success(request, 'PR 已一键审批')
    return redirect('supply_chain:pr_review_detail', pk=task.id)


@login_required
def pr_review_batch_approve(request):
    if request.method != 'POST':
        return redirect('supply_chain:pr_review_list')

    form = PRBatchApproveForm(request.POST)
    if not form.is_valid():
        messages.error(request, '批量审批备注无效')
        return redirect('supply_chain:pr_review_list')

    note = form.cleaned_data['note']
    notify_ids = set()
    with transaction.atomic():
        tasks = list(_get_batch_approvable_pr_tasks(request.user).select_for_update())
        if not tasks:
            messages.warning(request, '当前没有可批量审批的 PR 任务')
            return redirect('supply_chain:pr_review_list')
        for task in tasks:
            task.status = PRReviewTask.STATUS_DONE
            task.reviewer = request.user
            task.save(update_fields=['status', 'reviewer', 'update_time'])
            if note:
                PRReviewEvidence.objects.create(
                    review_task=task,
                    label='批量审批备注',
                    value=note,
                )
            for user_id in {task.created_by_id, task.reviewer_id}:
                if user_id:
                    notify_ids.add(user_id)

    log_supply_chain_event(
        event_type='pr_review_batch_approved',
        title='PR 周期批量审批已完成',
        object_type='pr_review_task',
        payload={'task_codes': [task.code for task in tasks], 'note': note},
        operator=request.user,
    )
    if notify_ids:
        send_supply_chain_notification(
            title='PR 周期批量审批完成',
            content=f'本次已完成 {len(tasks)} 条 PR 审批放行。',
            user_ids=list(notify_ids),
            related_object_type='pr_review_task',
            related_object_id=tasks[0].id,
            action_url=reverse('supply_chain:pr_review_list'),
            sender=request.user,
            priority=2,
        )
    messages.success(request, f'已批量审批 {len(tasks)} 条 PR 任务')
    return redirect('supply_chain:pr_review_list')


@login_required
def price_review_list(request):
    search = (request.GET.get('search') or '').strip()
    status = (request.GET.get('status') or '').strip()
    orders = supply_chain_scope(request.user,
        PriceReviewOrder.objects.select_related('inventory_item', 'supplier', 'conclusion').prefetch_related('components', 'documents'))
    if search:
        orders = orders.filter(
            Q(code__icontains=search) |
            Q(inventory_item__name__icontains=search) |
            Q(inventory_item__code__icontains=search) |
            Q(supplier__name__icontains=search)
        )
    if status:
        orders = orders.filter(status=status)
    page_obj = _paginate_queryset(request, orders, per_page=8)
    context = {
        'page_title': '单价智能复核',
        'orders': page_obj,
        'page_obj': page_obj,
        'search': search,
        'status': status,
        'status_choices': PriceReviewOrder.STATUS_CHOICES,
        'total_count': orders.count(),
        'exception_count': orders.filter(status=PriceReviewOrder.STATUS_EXCEPTION).count(),
        'approved_count': orders.filter(status=PriceReviewOrder.STATUS_APPROVED).count(),
    }
    context.update(_build_supply_chain_source_summary(request.user))
    return render(request, 'supply_chain/price_review_list.html', context)


@login_required
def price_review_create(request):
    if request.method == 'POST':
        form = PriceReviewOrderForm(request.POST)
        if form.is_valid():
            order = form.save(commit=False)
            order.code = _generate_serial('PRC', PriceReviewOrder)
            order.created_by = request.user
            order.save()
            messages.success(request, '单价复核单已创建')
            return redirect('supply_chain:price_review_list')
    else:
        form = PriceReviewOrderForm()
    return render(request, 'supply_chain/price_review_form.html', {
        'page_title': '新建单价复核单',
        'form': form,
    })


@login_required
def price_review_detail(request, pk):
    order = get_object_or_404(
        supply_chain_scope(request.user, PriceReviewOrder.objects.select_related(
            'purchase_order', 'inventory_item', 'supplier', 'created_by',
        ).prefetch_related('documents', 'components')),
        pk=pk,
    )
    price_history = PurchasePriceHistory.objects.none()
    if order.inventory_item_id:
        price_history = PurchasePriceHistory.objects.filter(item=order.inventory_item)
        if order.supplier_id:
            price_history = price_history.filter(supplier=order.supplier)
        from apps.system.middleware.data_permission_middleware import DataScopeFilter

        price_history = DataScopeFilter.filter_by_data_owner(
            request.user, price_history, owner_field='creator_id')
        price_history = price_history.select_related('supplier')[:12]
    history_values = [str(row.unit_price) for row in price_history]
    conclusion_result_labels = {
        'approved': '价格合理',
        'exception': '价格异常',
        'pending': '待分析',
    }
    conclusion_risk_labels = {
        'high': '高风险',
        'medium': '中风险',
        'low': '低风险',
        'unknown': '待判断',
    }
    conclusion = getattr(order, 'conclusion', None)
    latest_analysis_event = SupplyChainEventLog.objects.filter(
        object_type='price_review_order',
        object_id=order.id,
        event_type='price_review_analyzed',
    ).first()
    context = {
        'page_title': '单价复核工作台',
        'order': order,
        'documents': order.documents.order_by('-create_time'),
        'components': order.components.all(),
        'price_history': price_history,
        'historical_prices_csv': ','.join(history_values),
        'market_reference': history_values[0] if history_values else '',
        'target_price': (
            order.inventory_item.standard_cost
            if order.inventory_item_id else ''
        ),
        'conclusion_result_label': conclusion_result_labels.get(
            getattr(conclusion, 'result', 'pending'),
            getattr(conclusion, 'result', '待分析'),
        ),
        'conclusion_risk_label': conclusion_risk_labels.get(
            getattr(conclusion, 'risk_level', 'unknown'),
            getattr(conclusion, 'risk_level', '待判断'),
        ),
        'analysis_reference_inputs': (
            latest_analysis_event.payload.get('reference_inputs', {})
            if latest_analysis_event else {}
        ),
        'events': _get_object_events('price_review_order', order.id),
        'source_url': _source_url(request.user, 'purchase_order', order.purchase_order_id),
    }
    return render(request, 'supply_chain/price_review_detail.html', context)


@login_required
def price_review_analyze(request, pk):
    order = get_object_or_404(supply_chain_scope(
        request.user, PriceReviewOrder.objects.select_related('inventory_item', 'supplier')), pk=pk)
    if request.method != 'POST':
        return redirect('supply_chain:price_review_detail', pk=pk)

    form = PriceReviewAnalyzeForm(request.POST)
    if not form.is_valid():
        messages.error(request, '单价复核参数无效')
        return redirect('supply_chain:price_review_detail', pk=pk)

    parsed_payload = {
        key: form.cleaned_data.get(key)
        for key in PRICE_COMPONENT_FIELDS
    }
    if not any(value not in (None, '') for value in parsed_payload.values()):
        latest_document = order.documents.order_by('-create_time', '-id').first()
        if latest_document is not None:
            parsed_payload = _coerce_price_payload_from_document(latest_document)
    components = normalize_price_components(parsed_payload)
    if not components:
        messages.error(request, '缺少可用的成本拆解数据，请先解析规格书或填写成本项')
        return redirect('supply_chain:price_review_detail', pk=pk)
    reference_map = {
        '原材料': order.inventory_item.latest_cost or order.inventory_item.average_cost or order.inventory_item.standard_cost,
    } if order.inventory_item_id else {}
    component_rows = compare_component_amounts(components, reference_map)
    history = _price_history_from_text(form.cleaned_data.get('historical_prices'))
    market_price = form.cleaned_data.get('market_price') or (history[-1] if history else Decimal('0'))
    target_price = form.cleaned_data.get('target_price') or (
        order.inventory_item.standard_cost if order.inventory_item_id else Decimal('0')
    )
    conclusion_payload = build_price_review_conclusion(
        quoted_price=order.quoted_price,
        component_rows=component_rows,
        historical_prices=history,
        market_price=market_price,
        target_price=target_price,
    )
    history_average = (
        sum(history, Decimal('0')) / Decimal(len(history))
        if history else Decimal('0')
    )
    component_summary = '; '.join(
        f"{row['component_name']}:{row['amount']}"
        for row in component_rows
    )
    ai_conclusion = supply_chain_ai.analyze_price_review(
        item_name=str(order.inventory_item or order.code),
        quoted_price=order.quoted_price,
        component_summary=component_summary,
        market_price=market_price,
        history_avg=history_average,
    )
    if ai_conclusion.get('result') in {'approved', 'exception'}:
        conclusion_payload['result'] = ai_conclusion['result']
    if ai_conclusion.get('risk_level') in {'high', 'medium', 'low'}:
        conclusion_payload['risk_level'] = ai_conclusion['risk_level']
    for key in ('summary', 'abnormal_items', 'negotiation_points'):
        if ai_conclusion.get(key):
            conclusion_payload[key] = ai_conclusion[key]

    with transaction.atomic():
        order.status = (
            PriceReviewOrder.STATUS_EXCEPTION
            if conclusion_payload['result'] == 'exception'
            else PriceReviewOrder.STATUS_APPROVED
        )
        order.ai_summary = conclusion_payload['summary']
        order.save(update_fields=['status', 'ai_summary', 'update_time'])
        order.components.all().delete()
        for row in component_rows:
            PriceReviewComponent.objects.create(
                review_order=order,
                component_type=row['component_type'],
                component_name=row['component_name'],
                amount=row['amount'],
                reference_amount=row['reference_amount'],
                is_abnormal=row['is_abnormal'],
                remark='系统自动拆解',
            )
        PriceReviewConclusion.objects.update_or_create(
            review_order=order,
            defaults={
                'result': conclusion_payload['result'],
                'risk_level': conclusion_payload['risk_level'],
                'summary': conclusion_payload['summary'],
                'abnormal_items': conclusion_payload['abnormal_items'],
                'negotiation_points': conclusion_payload['negotiation_points'],
                'reviewer': request.user,
            },
        )

    reference_inputs = {
        'historical_prices': [str(value) for value in history],
        'market_price': str(market_price),
        'target_price': str(target_price),
    }
    log_supply_chain_event(
        event_type='price_review_analyzed',
        title=f'单价复核单 {order.code} 已完成分析',
        object_type='price_review_order',
        object_id=order.id,
        payload={
            **conclusion_payload,
            'reference_inputs': reference_inputs,
        },
        operator=request.user,
    )
    if order.created_by_id:
        send_supply_chain_notification(
            title=f'单价复核完成: {order.code}',
            content=conclusion_payload['summary'],
            user_ids=[order.created_by_id],
            related_object_type='price_review_order',
            related_object_id=order.id,
            action_url=reverse('supply_chain:price_review_detail', args=[order.id]),
            sender=request.user,
            priority=3 if conclusion_payload['result'] == 'exception' else 2,
        )
    messages.success(request, '单价复核分析完成')
    return redirect('supply_chain:price_review_detail', pk=order.id)


@login_required
def price_review_parse_document(request, pk):
    order = get_object_or_404(
        supply_chain_scope(request.user, PriceReviewOrder.objects.all()), pk=pk)
    if request.method != 'POST':
        return redirect('supply_chain:price_review_detail', pk=pk)

    form = PriceReviewDocumentForm(request.POST, request.FILES)
    if not form.is_valid():
        messages.error(request, '规格书解析参数无效')
        return redirect('supply_chain:price_review_detail', pk=pk)

    document_file = form.cleaned_data.get('document_file')
    raw_text = form.cleaned_data.get('raw_text', '')
    file_name = ''
    if document_file is not None:
        from apps.contract.contract_review_service import parse_contract_file

        file_name = document_file.name
        raw_text = parse_contract_file(document_file)

    parsed_payload = parse_price_review_document_text(raw_text)
    ai_payload = supply_chain_ai.parse_spec_document(raw_text)
    for field_name in PRICE_COMPONENT_FIELDS:
        ai_value = ai_payload.get(field_name)
        if ai_value not in (None, ''):
            parsed_payload[field_name] = f'{_decimal_from_ai(ai_value, parsed_payload.get(field_name, 0)):.4f}'
    with transaction.atomic():
        order.status = PriceReviewOrder.STATUS_PARSING
        order.save(update_fields=['status', 'update_time'])
        PriceReviewDocument.objects.update_or_create(
            review_order=order,
            file_name=file_name or 'manual-input.txt',
            defaults={
                'file_path': '',
                'raw_text': raw_text,
                'parsed_payload': parsed_payload,
            },
        )

    log_supply_chain_event(
        event_type='price_review_document_parsed',
        title=f'单价复核单 {order.code} 已完成规格书解析',
        object_type='price_review_order',
        object_id=order.id,
        payload={'file_name': file_name or 'manual-input.txt', 'parsed_fields': sorted(parsed_payload.keys())},
        operator=request.user,
    )
    messages.success(request, '规格书解析完成，可直接发起单价分析')
    return redirect('supply_chain:price_review_detail', pk=order.id)


@login_required
def sample_list(request):
    search = (request.GET.get('search') or '').strip()
    status = (request.GET.get('status') or '').strip()
    sample_requests = supply_chain_scope(request.user,
        SampleRequest.objects.select_related('supplier', 'engineer', 'requested_by').prefetch_related('receipts', 'pickup_records'))
    if search:
        sample_requests = sample_requests.filter(
            Q(code__icontains=search) |
            Q(material_name__icontains=search) |
            Q(specification__icontains=search) |
            Q(engineer__username__icontains=search)
        )
    if status:
        sample_requests = sample_requests.filter(status=status)
    page_obj = _paginate_queryset(request, sample_requests, per_page=8)
    stats = get_sample_statistics(request.user)
    sample_insight = get_ai_insight('sample', 'sample_priority', user=request.user)
    context = {
        'page_title': '打样管理',
        'requests': page_obj,
        'page_obj': page_obj,
        'search': search,
        'status': status,
        'status_choices': SampleRequest.STATUS_CHOICES,
        'total_count': sample_requests.count(),
        'pickup_pending_count': sample_requests.filter(status=SampleRequest.STATUS_PICKUP_PENDING).count(),
        'picked_up_count': sample_requests.filter(status=SampleRequest.STATUS_PICKED_UP).count(),
        'overdue_pickup_count': stats['overdue_count'],
        'ai_sample_advice': sample_insight.content if sample_insight else '',
        'ai_sample_insight': sample_insight,
    }
    context.update(_build_supply_chain_source_summary(request.user))
    return render(request, 'supply_chain/sample_list.html', context)


@login_required
def sample_create(request):
    if request.method == 'POST':
        form = SampleRequestForm(request.POST)
        if form.is_valid():
            sample_request = form.save(commit=False)
            sample_request.code = generate_business_code('SMP')
            sample_request.requested_by = request.user
            sample_request.status = SampleRequest.STATUS_ORDERED
            sample_request.save()
            messages.success(request, '打样申请已创建')
            return redirect('supply_chain:sample_list')
    else:
        form = SampleRequestForm()
    return render(request, 'supply_chain/sample_form.html', {
        'page_title': '新建打样申请',
        'form': form,
    })


@login_required
def sample_detail(request, pk):
    sample_request = get_object_or_404(
        supply_chain_scope(request.user, SampleRequest.objects.select_related(
            'supplier', 'engineer', 'requested_by',
        ).prefetch_related('receipts', 'pickup_records')),
        pk=pk,
    )
    latest_receipt = sample_request.receipts.order_by('-received_at').first()
    context = {
        'page_title': '打样业务工作台',
        'sample_request': sample_request,
        'latest_receipt': latest_receipt,
        'pickup_overdue': bool(
            latest_receipt
            and sample_request.status == SampleRequest.STATUS_PICKUP_PENDING
            and is_pickup_overdue(latest_receipt.received_at, current_time=timezone.now())
        ),
        'events': _get_object_events('sample_request', sample_request.id),
    }
    return render(request, 'supply_chain/sample_detail.html', context)


@login_required
def sample_receive(request, pk):
    sample_request = get_object_or_404(
        supply_chain_scope(request.user, SampleRequest.objects.all()), pk=pk)
    if request.method != 'POST':
        return redirect('supply_chain:sample_detail', pk=pk)

    form = SampleReceiptForm(request.POST, request.FILES)
    if not form.is_valid():
        messages.error(request, '到货信息无效')
        return redirect('supply_chain:sample_detail', pk=pk)
    if sample_request.status not in {SampleRequest.STATUS_DRAFT, SampleRequest.STATUS_ORDERED}:
        messages.error(request, '当前打样单状态不允许重复登记到货')
        return redirect('supply_chain:sample_detail', pk=pk)

    received_at = timezone.now()
    payload = build_receipt_payload(
        material_name=sample_request.material_name,
        specification=sample_request.specification,
        engineer_name=getattr(sample_request.engineer, 'name', '') or getattr(sample_request.engineer, 'username', ''),
        location=form.cleaned_data['location'],
        received_quantity=form.cleaned_data['received_quantity'],
    )
    photo_file = form.cleaned_data.get('photo_file')
    photo_path = ''
    with transaction.atomic():
        sample_request = supply_chain_scope(
            request.user, SampleRequest.objects.select_for_update()).get(pk=pk)
        if sample_request.status not in {SampleRequest.STATUS_DRAFT, SampleRequest.STATUS_ORDERED}:
            messages.error(request, '打样单状态已变化，请刷新页面后重试')
            return redirect('supply_chain:sample_detail', pk=pk)
        if photo_file:
            photo_path = default_storage.save(
                f'supply_chain/sample_receipts/{timezone.now():%Y/%m}/{photo_file.name}',
                photo_file,
            )
        SampleReceipt.objects.create(
            sample_request=sample_request,
            received_quantity=form.cleaned_data['received_quantity'],
            received_at=received_at,
            location=form.cleaned_data['location'],
            photo_path=photo_path,
            receiver=request.user,
        )
        sample_request.status = SampleRequest.STATUS_PICKUP_PENDING
        sample_request.save(update_fields=['status', 'update_time'])

    log_supply_chain_event(
        event_type='sample_received',
        title=f'样品 {sample_request.code} 已到货',
        object_type='sample_request',
        object_id=sample_request.id,
        payload=payload,
        operator=request.user,
    )
    notify_ids = [user_id for user_id in {sample_request.engineer_id, sample_request.requested_by_id} if user_id]
    send_supply_chain_notification(
        title=payload['notification_title'],
        content=payload['notification_message'],
        user_ids=notify_ids,
        related_object_type='sample_request',
        related_object_id=sample_request.id,
        action_url=reverse('supply_chain:sample_detail', args=[sample_request.id]),
        sender=request.user,
        priority=3,
    )
    messages.success(request, '样品到货已登记')
    return redirect('supply_chain:sample_detail', pk=sample_request.id)


@login_required
def sample_pickup(request, pk):
    sample_request = get_object_or_404(
        supply_chain_scope(request.user, SampleRequest.objects.all()), pk=pk)
    if request.method != 'POST':
        return redirect('supply_chain:sample_detail', pk=pk)

    form = SamplePickupForm(request.POST)
    if not form.is_valid():
        messages.error(request, '领样信息无效')
        return redirect('supply_chain:sample_detail', pk=pk)
    if sample_request.status != SampleRequest.STATUS_PICKUP_PENDING:
        messages.error(request, '当前打样单尚未进入待领样状态')
        return redirect('supply_chain:sample_detail', pk=pk)

    latest_receipt = sample_request.receipts.order_by('-received_at').first()
    if latest_receipt is None:
        messages.error(request, '尚未登记到货，不能确认领样')
        return redirect('supply_chain:sample_detail', pk=pk)
    picked_at = timezone.now()
    overdue = is_pickup_overdue(
        received_at=latest_receipt.received_at if latest_receipt else None,
        current_time=picked_at,
    )
    with transaction.atomic():
        sample_request = supply_chain_scope(
            request.user, SampleRequest.objects.select_for_update()).get(pk=pk)
        if sample_request.status != SampleRequest.STATUS_PICKUP_PENDING:
            messages.error(request, '打样单状态已变化，请刷新页面后重试')
            return redirect('supply_chain:sample_detail', pk=pk)
        latest_receipt = sample_request.receipts.order_by('-received_at').first()
        if latest_receipt is None:
            messages.error(request, '尚未登记到货，不能确认领样')
            return redirect('supply_chain:sample_detail', pk=pk)
        picked_at = timezone.now()
        overdue = is_pickup_overdue(
            received_at=latest_receipt.received_at,
            current_time=picked_at,
        )
        SamplePickupRecord.objects.create(
            sample_request=sample_request,
            picked_by=request.user,
            picked_at=picked_at,
            is_overdue=overdue,
            note=form.cleaned_data['note'],
        )
        sample_request.status = SampleRequest.STATUS_PICKED_UP
        sample_request.save(update_fields=['status', 'update_time'])

    log_supply_chain_event(
        event_type='sample_picked_up',
        title=f'样品 {sample_request.code} 已领样',
        object_type='sample_request',
        object_id=sample_request.id,
        payload={'is_overdue': overdue},
        operator=request.user,
    )
    messages.success(request, '领样已确认')
    return redirect('supply_chain:sample_detail', pk=sample_request.id)


dashboard.permission_required = 'user.view_supply_chain_dashboard'
inventory_analysis.permission_required = 'user.view_supply_chain_inventory_analysis'
forecast_list.permission_required = 'user.view_supply_chain_forecast'
forecast_create.permission_required = 'user.add_supply_chain_forecast'
forecast_detail.permission_required = 'user.view_supply_chain_forecast'
forecast_run.permission_required = 'user.add_supply_chain_forecast'
forecast_review.permission_required = 'user.approve_supply_chain_forecast'
outsource_list.permission_required = 'user.view_supply_chain_outsource'
outsource_create.permission_required = 'user.add_supply_chain_outsource'
outsource_detail.permission_required = 'user.view_supply_chain_outsource'
outsource_check.permission_required = 'user.change_supply_chain_outsource'
outsource_status_update.permission_required = 'user.change_supply_chain_outsource'
pr_review_list.permission_required = 'user.view_supply_chain_pr_review'
pr_review_create.permission_required = 'user.add_supply_chain_pr_review'
pr_review_detail.permission_required = 'user.view_supply_chain_pr_review'
pr_review_evaluate.permission_required = 'user.approve_supply_chain_pr_review'
pr_review_approve.permission_required = 'user.approve_supply_chain_pr_review'
pr_review_batch_approve.permission_required = 'user.approve_supply_chain_pr_review'
price_review_list.permission_required = 'user.view_supply_chain_price_review'
price_review_create.permission_required = 'user.add_supply_chain_price_review'
price_review_detail.permission_required = 'user.view_supply_chain_price_review'
price_review_parse_document.permission_required = 'user.change_supply_chain_price_review'
price_review_analyze.permission_required = 'user.approve_supply_chain_price_review'
sample_list.permission_required = 'user.view_supply_chain_sample'
sample_create.permission_required = 'user.add_supply_chain_sample'
sample_detail.permission_required = 'user.view_supply_chain_sample'
sample_receive.permission_required = 'user.change_supply_chain_sample'
sample_pickup.permission_required = 'user.change_supply_chain_sample'


# ============================================================
# Gap-fill views: sample remind, statistics, forecast trend,
# price review report, forecast QA, outsource from plan
# ============================================================

@login_required
def sample_remind(request, pk):
    """Send overdue pickup reminder for a sample request."""
    sample_request = get_object_or_404(
        supply_chain_scope(request.user, SampleRequest.objects.prefetch_related("receipts")), pk=pk)
    if request.method != "POST":
        return redirect("supply_chain:sample_detail", pk=pk)
    if sample_request.status != SampleRequest.STATUS_PICKUP_PENDING:
        messages.error(request, "当前打样单不在待领样状态，无法发送提醒")
        return redirect("supply_chain:sample_detail", pk=pk)

    latest_receipt = sample_request.receipts.order_by("-received_at").first()
    if latest_receipt is None:
        messages.error(request, "该打样单尚未登记到货")
        return redirect("supply_chain:sample_detail", pk=pk)

    from .services.sample_service import build_reminder_message, is_pickup_overdue
    now = timezone.now()
    if not is_pickup_overdue(latest_receipt.received_at, current_time=now):
        messages.warning(request, "尚未超期，可稍后再次提醒")
        return redirect("supply_chain:sample_detail", pk=pk)

    new_count = (latest_receipt.reminder_count or 0) + 1
    reminder = build_reminder_message(sample_request, latest_receipt, latest_receipt.reminder_count)
    with transaction.atomic():
        latest_receipt.pickup_reminded_at = now
        latest_receipt.reminder_count = new_count
        latest_receipt.save(update_fields=["pickup_reminded_at", "reminder_count"])

    engineer_id = sample_request.engineer_id
    notify_ids = [engineer_id] if engineer_id else []
    if notify_ids:
        send_supply_chain_notification(
            title=reminder["notification_title"],
            content=reminder["notification_message"],
            user_ids=notify_ids,
            related_object_type="sample_request",
            related_object_id=sample_request.id,
            action_url=reverse("supply_chain:sample_detail", args=[sample_request.id]),
            sender=request.user,
            priority=2,
        )

    log_supply_chain_event(
        event_type="sample_reminder_sent",
        title=f"打样单 {sample_request.code} 发送第 {new_count} 次领样提醒",
        object_type="sample_request",
        object_id=sample_request.id,
        payload={"reminder_count": new_count},
        operator=request.user,
    )
    messages.success(request, f"已发送第 {new_count} 次领样提醒到工程师")
    return redirect("supply_chain:sample_detail", pk=sample_request.id)


@login_required
def sample_statistics(request):
    """Sample monthly/quarterly statistics dashboard."""
    stats = get_sample_statistics(request.user)
    context = {
        "page_title": "打样台账统计",
        **stats,
    }
    return render(request, "supply_chain/sample_statistics.html", context)


@login_required
def forecast_trend(request):
    """Historical forecast accuracy trend analysis."""
    product_id = (request.GET.get("product_id") or "").strip()
    product = None
    if product_id:
        if not product_id.isascii() or not product_id.isdecimal() or len(product_id) > 18:
            return HttpResponseBadRequest('产品参数无效')
        visible_product_ids = supply_chain_scope(
            request.user, DemandForecastPlan.objects.all()).values('product_id')
        product = get_object_or_404(Product.objects.filter(pk__in=visible_product_ids), pk=int(product_id))
    trend = build_forecast_trend_data(product=product, user=request.user)
    context = {
        "page_title": "预测历史趋势",
        "product": product,
        "product_id": product_id,
        "products": Product.objects.filter(
            pk__in=supply_chain_scope(request.user, DemandForecastPlan.objects.all()).values('product_id')
        ).order_by('name', 'pk'),
        **trend,
    }
    return render(request, "supply_chain/forecast_trend.html", context)


@login_required
def price_review_report(request):
    """Price review cost breakdown report."""
    report = build_price_review_report(request.user)
    context = {
        "page_title": "单价复核成本报表",
        **report,
    }
    return render(request, "supply_chain/price_review_report.html", context)


@login_required
def forecast_qa(request, pk):
    """Conversational Q&A about a forecast plan."""
    plan = get_object_or_404(
        supply_chain_scope(request.user,
            DemandForecastPlan.objects.prefetch_related("results__reviews")),
        pk=pk,
    )
    result = plan.results.order_by("-create_time").first()
    qa_context = {}
    if result:
        history = list(
            supply_chain_scope(request.user, DemandForecastResult.objects.filter(
                forecast_plan__product_id=plan.product_id,
            )).exclude(forecast_plan_id=plan.id).order_by("-create_time")[:5]
        )
        qa_context = {
            "result": result,
            "predicted": str(result.predicted_quantity),
            "recommended": str(result.recommended_quantity),
            "confidence": str(result.confidence),
            "risk_level": result.risk_level,
            "history_count": len(history),
            "history_confidence": (
                round(float(sum(h.confidence for h in history) / len(history)), 2)
                if history else None
            ),
        }
    if request.method == "POST":
        question = (request.POST.get("question") or "").strip()
        answer = supply_chain_ai.answer_forecast_question(
            plan_name=plan.name,
            predicted_quantity=result.predicted_quantity if result else Decimal('0'),
            recommended_quantity=result.recommended_quantity if result else Decimal('0'),
            risk_level=result.risk_level if result else 'unknown',
            confidence=float(result.confidence) if result else 0,
            question=question,
        ) or _generate_forecast_answer(plan, result, question, qa_context)
        qa_context["question"] = question
        qa_context["answer"] = answer
    context = {
        "page_title": f"需求问答: {plan.name}",
        "plan": plan,
        **qa_context,
    }
    return render(request, "supply_chain/forecast_qa.html", context)


def _generate_forecast_answer(plan, result, question, ctx):
    """Simple rule-based forecast Q&A."""
    question_lower = question.lower()
    if "建议" in question or "备料" in question or "recommend" in question_lower:
        return (
            f"预测计划「{plan.name}」的建议备料量为 {ctx.get('recommended', 'N/A')}。"
            f"该数值基于当前库存、在制、在途和已备料数据综合计算得出，置信度 {ctx.get('confidence', 'N/A')}%。"
            f"风险等级为 {ctx.get('risk_level', 'N/A')}。"
        )
    if "准确" in question or "accuracy" in question_lower or "置信" in question:
        return (
            f"当前预测置信度为 {ctx.get('confidence', 'N/A')}%。"
            + (
                f"该产品历史 {ctx.get('history_count', 0)} 次预测平均置信度为 {ctx.get('history_confidence', 'N/A')}%。"
                if ctx.get("history_confidence") else ""
            )
        )
    if "风险" in question or "risk" in question_lower:
        risk_map = {"high": "高风险 — 建议立即补充备料", "medium": "中风险 — 持续关注库存水位", "low": "低风险 — 当前备料充足"}
        return risk_map.get(ctx.get("risk_level", ""), "未检测到明确风险。")
    if "库存" in question or "inventory" in question_lower:
        return (
            f"预测计划「{plan.name}」关联产品 {plan.product or '未指定'}，预测需求量为 {ctx.get('predicted', 'N/A')}，"
            f"建议备料 {ctx.get('recommended', 'N/A')}。当前系统已综合库存水位和周转情况自动计算建议值。"
        )
    return (
        f"关于预测计划「{plan.name}」：预测量 {ctx.get('predicted', 'N/A')}，"
        f"建议备料 {ctx.get('recommended', 'N/A')}，置信度 {ctx.get('confidence', 'N/A')}%，"
        f"风险等级 {ctx.get('risk_level', 'N/A')}。如需了解具体维度（建议/准确度/风险/库存），请进一步描述。"
    )


@login_required
def outsource_generate_from_plan(request):
    """Generate outsource issue orders from production plans."""
    if request.method == "POST":
        raw_ids = request.POST.getlist('plan_ids')
        if not raw_ids or len(raw_ids) > 100 or any(not pk.isascii() or not pk.isdecimal() or len(pk) > 18 for pk in raw_ids):
            messages.error(request, '请选择 1 至 100 个有效生产计划')
            return redirect("supply_chain:outsource_generate_from_plan")
        plan_ids = {int(pk) for pk in raw_ids}
        created_count = 0
        with transaction.atomic():
            for plan in eligible_production_plans(request.user).select_for_update().filter(pk__in=plan_ids).order_by('pk'):
                if has_usable_plan_bom(plan):
                    _, created = create_outsource_from_plan(plan, request.user)
                    created_count += int(created)

        messages.success(request, f'已生成 {created_count} 条委外发料单，跳过 {len(plan_ids) - created_count} 条已有单据或不符合生成条件的计划')
        return redirect("supply_chain:outsource_list")

    plans = eligible_production_plans(request.user).select_related('product', 'bom').annotate(
        has_existing=Exists(OutsourceIssueOrder.objects.filter(production_plan_id=OuterRef('pk'))),
        bom_has_lines=Exists(BOMItem.objects.filter(bom_id=OuterRef('bom_id'))),
        bom_has_invalid_lines=Exists(BOMItem.objects.filter(bom_id=OuterRef('bom_id'), quantity__lte=0)),
    ).order_by('-create_time', '-pk')
    page = _paginate_queryset(request, plans, per_page=50)
    for plan in page:
        plan.can_generate = bool(not plan.has_existing and plan.bom_id and plan.bom.status
                                 and plan.bom.product_id in (None, plan.product_id)
                                 and plan.bom_has_lines and not plan.bom_has_invalid_lines)
    context = {'page_title': '从生产计划生成委外发料单', 'plans': page}
    return render(request, "supply_chain/outsource_generate_from_plan.html", context)


sample_remind.permission_required = 'user.change_supply_chain_sample'
sample_statistics.permission_required = 'user.view_supply_chain_sample'
forecast_trend.permission_required = 'user.view_supply_chain_forecast'
forecast_qa.permission_required = 'user.view_supply_chain_forecast'
price_review_report.permission_required = 'user.view_supply_chain_price_review'
outsource_generate_from_plan.permission_required = 'user.add_supply_chain_outsource'


@login_required
def source_sync(request):
    if request.method != 'POST':
        return redirect('supply_chain:dashboard')

    target = (request.POST.get('target') or 'dashboard').strip()
    targets = {'dashboard': None, 'forecast_list': 'forecast', 'outsource_list': 'outsource',
               'pr_review_list': 'pr', 'price_review_list': 'price_review'}
    if target not in targets:
        return HttpResponseBadRequest('同步业务类型无效')
    kinds = source_sync_types(request.user)
    kind = targets[target]
    if kind:
        kinds &= {kind}
    view_code = 'pr_review' if kind == 'pr' else kind or 'dashboard'
    if not kinds or not request.user.has_perm(f'user.view_supply_chain_{view_code}'):
        return HttpResponseForbidden('没有权限同步此业务来源')
    result = sync_supply_chain_sources(user=request.user, kinds=kinds)
    labels = {'forecast': '预测', 'outsource': '委外', 'pr': 'PR', 'price_review': '核价'}
    counts = '、'.join(f"{label} {result[f'{key}_created']} 条" for key, label in labels.items() if key in kinds)
    messages.success(request, f'同步完成，新增 {counts}。已有单据未重复创建。')
    if result['skipped']:
        messages.warning(request, f"跳过 {len(result['skipped'])} 条未绑定可用 BOM 的委外计划：" + '；'.join(result['skipped'][:3]))
    return redirect(f'supply_chain:{target}')


source_sync.permission_required = (
    'user.view_supply_chain_dashboard',
    'user.view_supply_chain_forecast',
    'user.view_supply_chain_outsource',
    'user.view_supply_chain_pr_review',
    'user.view_supply_chain_price_review',
)
