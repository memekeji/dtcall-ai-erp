import json

from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.conf import settings
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Q, Sum
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.utils.dateparse import parse_date
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from apps.crm.models import (
    CRMAuditLog,
    CustomerHealthSnapshot,
    Lead,
    MarketingCampaign,
    Opportunity,
    OpportunityStage,
    OpportunityStageHistory,
    Quote,
    ForecastSnapshot,
    RenewalPlan,
    SalesActivity,
    SalesPipeline,
    SalesTask,
)
from apps.crm.models import OptimisticLockError
from apps.customer.models import Customer, FollowRecord
from apps.department.models import Department

from .crm.events import publish_event
from .crm.analytics import pipeline_summary, sales_funnel, stage_duration_report
from .crm.permissions import lead_scope, opportunity_scope
from .crm.permissions import customer_scope
from .crm.services import (
    LeadLifecycleError,
    OpportunityLifecycleError,
    QuoteLifecycleError,
    accept_quote,
    add_quote_line,
    approve_quote,
    assign_lead,
    change_lead_status,
    convert_accepted_quote,
    convert_lead,
    create_quote,
    find_lead_duplicates,
    opportunity_risk_signals,
    reject_quote,
    revise_rejected_quote,
    submit_quote,
    transition_opportunity,
)
from .crm.customer_merge import merge_customers
from .crm.campaigns import build_campaign_audience, create_campaign, queue_campaign_delivery
from .crm.secure_export import export_customers_csv
from .crm_forms import LeadForm, QuoteForm


User = get_user_model()
MAX_BATCH_SIZE = 100


def _json_error(message, *, status=400, errors=None):
    return JsonResponse({
        'code': status,
        'message': message,
        'errors': errors or {},
    }, status=status)


def _form_errors(form):
    return {
        field: [item['message'] for item in messages]
        for field, messages in form.errors.get_json_data().items()
    }


def _parse_json(request):
    try:
        data = json.loads(request.body or b'{}')
    except (json.JSONDecodeError, UnicodeDecodeError):
        return None, _json_error('请求数据不是有效的 JSON')
    if not isinstance(data, dict):
        return None, _json_error('请求数据必须是 JSON 对象')
    return data, None


def _parse_ids(data):
    values = data.get('ids')
    if not isinstance(values, list) or not values:
        raise ValueError('请选择至少一条线索')
    if len(values) > MAX_BATCH_SIZE:
        raise ValueError(f'单次最多处理 {MAX_BATCH_SIZE} 条线索')
    result = []
    seen = set()
    for value in values:
        try:
            lead_id = int(value)
        except (TypeError, ValueError) as exc:
            raise ValueError('线索 ID 必须是正整数') from exc
        if lead_id <= 0:
            raise ValueError('线索 ID 必须是正整数')
        if lead_id not in seen:
            result.append(lead_id)
            seen.add(lead_id)
    return result


def _display_user(user):
    if user is None:
        return '未分配'
    return (getattr(user, 'name', '') or user.get_full_name() or user.username)


def _serialize_lead(lead):
    return {
        'id': lead.id,
        'company_name': lead.company_name,
        'contact_name': lead.contact_name,
        'position': lead.position,
        'phone': lead.phone,
        'email': lead.email,
        'source': lead.source,
        'industry': lead.industry,
        'product_interest': lead.product_interest,
        'status': lead.status,
        'status_label': lead.get_status_display(),
        'score': lead.score,
        'owner_id': lead.owner_id,
        'owner_name': _display_user(lead.owner),
        'department_id': lead.department_id,
        'department_name': lead.department.name if lead.department else '未分配',
        'next_follow_at': lead.next_follow_at.strftime('%Y-%m-%d %H:%M') if lead.next_follow_at else '',
        'last_activity_at': lead.last_activity_at.strftime('%Y-%m-%d %H:%M') if lead.last_activity_at else '',
        'created_at': lead.created_at.strftime('%Y-%m-%d %H:%M'),
    }


def _scoped_lead_or_404(user, lead_id, *, lock=False):
    queryset = lead_scope(user).select_related('owner', 'department')
    if lock:
        queryset = queryset.select_for_update()
    lead = queryset.filter(pk=lead_id).first()
    if lead is None:
        raise Http404('线索不存在或无权访问')
    return lead


def _lead_page_context(user, **extra):
    context = {
        'lead_statuses': Lead.Status.choices,
        'owners': User.objects.filter(is_active=True, status=1).order_by('name', 'username', 'id'),
        'departments': Department.objects.filter(status=1).order_by('sort', 'id'),
    }
    context.update(extra)
    return context


@login_required
@require_GET
def crm_lead_list(request):
    return render(request, 'customer/crm/lead_list.html', _lead_page_context(request.user))


@login_required
@require_GET
def crm_lead_list_data(request):
    queryset = lead_scope(request.user).select_related('owner', 'department')
    query = request.GET.get('q', '').strip()
    if query:
        queryset = queryset.filter(
            Q(company_name__icontains=query)
            | Q(contact_name__icontains=query)
            | Q(phone__icontains=query)
            | Q(email__icontains=query)
            | Q(product_interest__icontains=query)
        )
    status = request.GET.get('status', '').strip()
    valid_statuses = {value for value, _ in Lead.Status.choices}
    if status in valid_statuses:
        queryset = queryset.filter(status=status)
    owner_id = request.GET.get('owner_id', '').strip()
    department_id = request.GET.get('department_id', '').strip()
    if owner_id.isdigit():
        queryset = queryset.filter(owner_id=int(owner_id))
    if department_id.isdigit():
        queryset = queryset.filter(department_id=int(department_id))

    try:
        page = max(int(request.GET.get('page', 1)), 1)
        limit = min(max(int(request.GET.get('limit', 20)), 1), 100)
    except (TypeError, ValueError):
        return _json_error('分页参数无效')
    count = queryset.count()
    offset = (page - 1) * limit
    rows = [_serialize_lead(lead) for lead in queryset[offset:offset + limit]]
    return JsonResponse({'code': 0, 'message': '', 'count': count, 'data': rows})


@login_required
@require_http_methods(['GET', 'POST'])
def crm_lead_create(request):
    if request.method == 'GET':
        return render(request, 'customer/crm/lead_form.html', _lead_page_context(
            request.user,
            form=LeadForm(),
            lead=None,
        ))
    form = LeadForm(request.POST)
    if not form.is_valid():
        return _json_error('请检查表单内容', errors=_form_errors(form))
    with transaction.atomic():
        lead = form.save(commit=False)
        lead.created_by = request.user
        lead.owner = request.user
        lead.department = Department.objects.filter(pk=getattr(request.user, 'did', 0), status=1).first()
        lead.save()
        CRMAuditLog.objects.create(
            actor=request.user,
            object_type='crm.lead',
            object_id=str(lead.id),
            action='lead_created',
            after_data=_serialize_lead(lead),
            source='crm.lead_center',
        )
        publish_event(
            event_type='lead.created',
            aggregate_type='crm.lead',
            aggregate_id=str(lead.id),
            idempotency_key=f'lead.created:{lead.id}',
            payload={'lead_id': lead.id, 'owner_id': lead.owner_id},
        )
    return JsonResponse({'code': 0, 'message': '线索已创建', 'data': {'id': lead.id}}, status=201)


@login_required
@require_http_methods(['GET', 'POST'])
def crm_lead_edit(request, pk):
    try:
        lead = _scoped_lead_or_404(request.user, pk)
    except Http404:
        if request.method == 'POST':
            return _json_error('线索不存在或无权访问', status=404)
        raise
    if request.method == 'GET':
        return render(request, 'customer/crm/lead_form.html', _lead_page_context(
            request.user,
            form=LeadForm(instance=lead),
            lead=lead,
        ))
    form = LeadForm(request.POST, instance=lead)
    if not form.is_valid():
        return _json_error('请检查表单内容', errors=_form_errors(form))
    before_data = _serialize_lead(lead)
    with transaction.atomic():
        lead = form.save()
        CRMAuditLog.objects.create(
            actor=request.user,
            object_type='crm.lead',
            object_id=str(lead.id),
            action='lead_updated',
            before_data=before_data,
            after_data=_serialize_lead(lead),
            source='crm.lead_center',
        )
        publish_event(
            event_type='lead.updated',
            aggregate_type='crm.lead',
            aggregate_id=str(lead.id),
            idempotency_key=f'lead.updated:{lead.id}:{lead.updated_at.isoformat()}',
            payload={'lead_id': lead.id},
        )
    return JsonResponse({'code': 0, 'message': '线索已更新', 'data': {'id': lead.id}})


@login_required
@require_GET
def crm_lead_detail(request, pk):
    lead = _scoped_lead_or_404(request.user, pk)
    duplicates = find_lead_duplicates(lead).filter(pk__in=lead_scope(request.user))
    return render(request, 'customer/crm/lead_detail.html', {
        'lead': lead,
        'duplicates': duplicates.select_related('owner')[:20],
    })


@login_required
@require_GET
def crm_lead_duplicate_preview(request):
    lead_id = request.GET.get('lead_id', '').strip()
    if not lead_id.isdigit():
        return _json_error('lead_id 必须是正整数')
    try:
        lead = _scoped_lead_or_404(request.user, int(lead_id))
    except Http404:
        return _json_error('线索不存在或无权访问', status=404)
    visible_ids = lead_scope(request.user).values_list('id', flat=True)
    duplicates = find_lead_duplicates(lead).filter(pk__in=visible_ids).select_related('owner', 'department')
    return JsonResponse({
        'code': 0,
        'message': '',
        'count': duplicates.count(),
        'data': [_serialize_lead(item) for item in duplicates[:50]],
    })


def _batch_response(results):
    success = sum(1 for result in results if result['ok'])
    return JsonResponse({
        'code': 0,
        'message': '批量操作已完成',
        'summary': {'success': success, 'failed': len(results) - success},
        'results': results,
    })


@login_required
@require_POST
def crm_lead_assign(request):
    data, error = _parse_json(request)
    if error:
        return error
    try:
        lead_ids = _parse_ids(data)
        owner_id = int(data.get('owner_id'))
        department_id = int(data.get('department_id'))
    except (TypeError, ValueError) as exc:
        return _json_error(str(exc) or '负责人和部门参数无效')
    owner = User.objects.filter(pk=owner_id, is_active=True, status=1).first()
    department = Department.objects.filter(pk=department_id, status=1).first()
    if owner is None or department is None:
        return _json_error('负责人或部门不存在或已停用')

    results = []
    for lead_id in lead_ids:
        try:
            with transaction.atomic():
                _scoped_lead_or_404(request.user, lead_id, lock=True)
                lead = assign_lead(lead_id, owner=owner, department=department)
                CRMAuditLog.objects.create(
                    actor=request.user,
                    object_type='crm.lead',
                    object_id=str(lead.id),
                    action='lead_assigned',
                    after_data={'owner_id': owner.id, 'department_id': department.id},
                    source='crm.lead_center',
                )
            results.append({'id': lead_id, 'ok': True, 'message': '已分配'})
        except (Http404, LeadLifecycleError, ValidationError) as exc:
            results.append({'id': lead_id, 'ok': False, 'message': str(exc)})
    return _batch_response(results)


@login_required
@require_POST
def crm_lead_invalidate(request):
    data, error = _parse_json(request)
    if error:
        return error
    reason = str(data.get('reason') or '').strip()
    if not reason:
        return _json_error('无效原因不能为空')
    try:
        lead_ids = _parse_ids(data)
    except ValueError as exc:
        return _json_error(str(exc))

    results = []
    for lead_id in lead_ids:
        try:
            with transaction.atomic():
                _scoped_lead_or_404(request.user, lead_id, lock=True)
                lead = change_lead_status(
                    lead_id,
                    Lead.Status.INVALID,
                    invalid_reason=reason,
                )
                CRMAuditLog.objects.create(
                    actor=request.user,
                    object_type='crm.lead',
                    object_id=str(lead.id),
                    action='lead_invalidated',
                    after_data={'status': lead.status, 'invalid_reason': reason},
                    source='crm.lead_center',
                )
            results.append({'id': lead_id, 'ok': True, 'message': '已作废'})
        except (Http404, LeadLifecycleError, ValidationError) as exc:
            results.append({'id': lead_id, 'ok': False, 'message': str(exc)})
    return _batch_response(results)


@login_required
@require_http_methods(['GET', 'POST'])
def crm_lead_convert(request, pk):
    try:
        lead = _scoped_lead_or_404(request.user, pk)
    except Http404:
        if request.method == 'POST':
            return _json_error('线索不存在或无权访问', status=404)
        raise
    if request.method == 'GET':
        return render(request, 'customer/crm/lead_convert.html', {'lead': lead})
    try:
        with transaction.atomic():
            _scoped_lead_or_404(request.user, pk, lock=True)
            result = convert_lead(pk, actor=request.user)
    except (LeadLifecycleError, ValidationError) as exc:
        return _json_error(str(exc))
    return JsonResponse({
        'code': 0,
        'message': '线索已转化',
        'data': {
            'lead_id': result.lead.id,
            'customer_id': result.customer_id,
            'contact_id': result.contact_id,
            'opportunity_id': result.opportunity.id if result.opportunity else None,
        },
    })


def _scoped_opportunity_or_404(user, opportunity_id, *, lock=False):
    queryset = opportunity_scope(user).select_related(
        'customer', 'owner', 'department', 'pipeline', 'stage', 'primary_contact'
    )
    if lock:
        queryset = queryset.select_for_update()
    opportunity = queryset.filter(pk=opportunity_id).first()
    if opportunity is None:
        raise Http404('商机不存在或无权访问')
    return opportunity


def _serialize_opportunity(opportunity, *, include_risks=False):
    payload = {
        'id': opportunity.id,
        'name': opportunity.name,
        'customer_id': opportunity.customer_id,
        'customer_name': opportunity.customer.name,
        'pipeline_id': opportunity.pipeline_id,
        'pipeline_name': opportunity.pipeline.name,
        'stage_id': opportunity.stage_id,
        'stage_name': opportunity.stage.name,
        'stage_type': opportunity.stage.stage_type,
        'owner_id': opportunity.owner_id,
        'owner_name': _display_user(opportunity.owner),
        'amount': str(opportunity.amount),
        'currency': opportunity.currency,
        'probability': str(opportunity.probability),
        'forecast_category': opportunity.forecast_category,
        'forecast_category_label': opportunity.get_forecast_category_display(),
        'expected_close_date': opportunity.expected_close_date.isoformat() if opportunity.expected_close_date else '',
        'version': opportunity.version,
        'stage_entered_at': opportunity.stage_entered_at.strftime('%Y-%m-%d %H:%M') if opportunity.stage_entered_at else '',
    }
    if include_risks:
        payload['risks'] = opportunity_risk_signals(opportunity)
    return payload


def _parse_positive_int(value, field_name):
    try:
        value = int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f'{field_name} 必须是正整数') from exc
    if value <= 0:
        raise ValueError(f'{field_name} 必须是正整数')
    return value


def _parse_optional_datetime(value, field_name):
    if value in (None, ''):
        return None
    if not isinstance(value, str):
        raise ValueError(f'{field_name} 格式无效')
    parsed = parse_datetime(value)
    if parsed is None:
        raise ValueError(f'{field_name} 格式无效')
    if settings.USE_TZ and timezone.is_naive(parsed):
        parsed = timezone.make_aware(parsed, timezone.get_current_timezone())
    return parsed


def _task_scope(user):
    visible_opportunity_ids = opportunity_scope(user).values_list('id', flat=True)
    return SalesTask.active.filter(Q(owner_id=user.id) | Q(opportunity_id__in=visible_opportunity_ids)).distinct()


def _quote_scope(user):
    return Quote.active.filter(opportunity__in=opportunity_scope(user))


def _scoped_quote_or_404(user, quote_id, *, lock=False):
    queryset = _quote_scope(user).select_related('opportunity', 'customer', 'created_by', 'approved_by')
    if lock:
        queryset = queryset.select_for_update()
    quote = queryset.filter(pk=quote_id).first()
    if quote is None:
        raise Http404('报价不存在或无权访问')
    return quote


def _serialize_quote(quote):
    return {
        'id': quote.id,
        'quote_number': quote.quote_number,
        'opportunity_id': quote.opportunity_id,
        'opportunity_name': quote.opportunity.name,
        'customer_id': quote.customer_id,
        'customer_name': quote.customer.name,
        'status': quote.status,
        'status_label': quote.get_status_display(),
        'approval_status': quote.approval_status,
        'currency': quote.currency,
        'total_amount': str(quote.total_amount),
        'valid_until': quote.valid_until.isoformat() if quote.valid_until else '',
        'created_at': quote.created_at.strftime('%Y-%m-%d %H:%M'),
    }


def _record_activity_audit(*, actor, action, object_id, after_data):
    CRMAuditLog.objects.create(
        actor=actor,
        object_type='crm.sales_activity',
        object_id=str(object_id),
        action=action,
        after_data=after_data,
        source='crm.workbench',
    )


def _build_crm_dashboard_context(user, filters):
    leads = lead_scope(user)
    opportunities = opportunity_scope(user)
    if filters.get('start_date'):
        opportunities = opportunities.filter(created_at__date__gte=filters['start_date'])
        leads = leads.filter(created_at__date__gte=filters['start_date'])
    if filters.get('end_date'):
        opportunities = opportunities.filter(created_at__date__lte=filters['end_date'])
        leads = leads.filter(created_at__date__lte=filters['end_date'])

    summary = pipeline_summary(opportunity_queryset=opportunities)
    funnel = sales_funnel(lead_queryset=leads, opportunity_queryset=opportunities)
    drilldown = reverse('customer:crm_opportunity_list')
    return {
        'dashboard_metrics': [
            {'label': '开放管道金额', 'value': f"{summary['open_amount']:,.2f}", 'url': drilldown},
            {'label': '加权预测金额', 'value': f"{summary['weighted_amount']:,.2f}", 'url': drilldown},
            {'label': '商机总数', 'value': funnel['opportunities']['total'], 'url': drilldown},
            {
                'label': '赢单率',
                'value': f"{funnel['opportunities']['win_rate']:.2f}%",
                'url': drilldown + '?stage_type=won',
            },
        ],
        'funnel': funnel,
        'forecast_categories': summary['forecast_categories'],
        'stage_durations': stage_duration_report(
            history_queryset=OpportunityStageHistory.objects.filter(opportunity__in=opportunities)
        ),
        'filters': filters,
    }


@login_required
@require_GET
def crm_workbench(request):
    try:
        filters = _crm_date_filters(request)
    except ValueError as exc:
        return _json_error(str(exc))
    opportunities = opportunity_scope(request.user).select_related('stage')
    open_opportunities = opportunities.filter(stage__stage_type=OpportunityStage.StageType.OPEN)
    now = timezone.now()
    overdue_tasks = _task_scope(request.user).filter(
        status__in=('pending', 'in_progress'), due_at__lt=now
    )
    risk_opportunities = [
        opportunity for opportunity in open_opportunities
        if opportunity_risk_signals(opportunity)
    ]
    weighted_amount = sum(
        (opportunity.amount * opportunity.probability / 100 for opportunity in open_opportunities),
        start=0,
    )
    context = {
        'workbench_metrics': {
            'open_opportunities': {
                'label': '进行中商机', 'count': open_opportunities.count(),
                'amount': str(open_opportunities.aggregate(total=Sum('amount'))['total'] or 0),
                'url': reverse('customer:crm_opportunity_list'),
            },
            'overdue_tasks': {
                'label': '逾期任务', 'count': overdue_tasks.count(),
                'url': reverse('customer:crm_activity_task_center') + '?status=pending&overdue=1',
            },
            'risk_opportunities': {
                'label': '风险商机', 'count': len(risk_opportunities),
                'url': reverse('customer:crm_opportunity_list') + '?risk=1',
            },
            'weighted_pipeline': {
                'label': '加权管道金额', 'count': open_opportunities.count(),
                'amount': str(weighted_amount),
                'url': reverse('customer:crm_opportunity_list'),
            },
        },
        'overdue_tasks': overdue_tasks.select_related('customer', 'opportunity')[:10],
        'risk_opportunities': risk_opportunities[:10],
        'recent_activities': SalesActivity.active.filter(
            Q(opportunity_id__in=opportunities.values_list('id', flat=True))
            | Q(fieldvisit__isnull=False, customer__in=customer_scope(request.user))
        ).select_related('customer', 'opportunity', 'owner')[:10],
    }
    context.update(_build_crm_dashboard_context(request.user, filters))
    return render(request, 'customer/crm/workbench.html', context)


@login_required
@require_GET
def crm_customer_success(request):
    customers = customer_scope(request.user)
    plans = RenewalPlan.active.filter(customer__in=customers).select_related(
        'customer', 'contract', 'owner', 'health_snapshot', 'task'
    )
    health_rows = CustomerHealthSnapshot.objects.filter(
        customer__in=customers
    ).select_related('customer').order_by('customer_id', '-snapshot_date', '-id')
    latest_health = {}
    for snapshot in health_rows:
        latest_health.setdefault(snapshot.customer_id, snapshot)
    return render(request, 'customer/crm/customer_success.html', {
        'renewal_plans': plans[:200],
        'health_snapshots': list(latest_health.values())[:200],
        'renewal_count': plans.count(),
        'risk_count': sum(
            snapshot.level in ('risk', 'critical')
            for snapshot in latest_health.values()
        ),
    })


def _campaign_scope(user):
    queryset = MarketingCampaign.active.select_related('owner', 'created_by')
    if user.is_superuser:
        return queryset
    return queryset.filter(Q(owner=user) | Q(created_by=user))


def _scoped_campaign_or_404(user, campaign_id):
    campaign = _campaign_scope(user).filter(pk=campaign_id).first()
    if campaign is None:
        raise Http404('营销活动不存在或无权访问')
    return campaign


@login_required
@require_GET
def crm_campaign_list(request):
    campaigns = _campaign_scope(request.user).prefetch_related('members').order_by('-created_at', '-id')
    campaign_rows = []
    for campaign in campaigns[:100]:
        members = campaign.members.filter(deleted_at__isnull=True)
        campaign_rows.append({
            'campaign': campaign,
            'member_count': members.count(),
            'suppressed_count': members.filter(status='suppressed').count(),
            'queued_count': members.filter(status='queued').count(),
        })
    return render(request, 'customer/crm/campaign_list.html', {
        'campaign_rows': campaign_rows,
        'channel_choices': MarketingCampaign.CHANNEL_CHOICES,
        'status_choices': MarketingCampaign.STATUS_CHOICES,
    })


@login_required
@require_POST
def crm_campaign_create(request):
    data, error = _parse_json(request)
    if error:
        return error
    try:
        campaign = create_campaign(
            name=data.get('name'), channel=data.get('channel'),
            content_template=data.get('content_template'), objective=data.get('objective', ''),
            status=data.get('status', 'draft'), audience_filter=data.get('audience_filter') or {},
            owner=request.user, created_by=request.user,
        )
    except ValidationError as exc:
        return _json_error('营销活动创建失败', errors=getattr(exc, 'message_dict', {'__all__': exc.messages}))
    return JsonResponse({
        'code': 0, 'message': '营销活动已创建',
        'data': {'id': campaign.id, 'name': campaign.name},
    }, status=201)


@login_required
@require_POST
def crm_campaign_build_audience(request, pk):
    try:
        campaign = _scoped_campaign_or_404(request.user, pk)
        members = build_campaign_audience(campaign=campaign, actor=request.user)
    except Http404:
        return _json_error('营销活动不存在或无权访问', status=404)
    except ValidationError as exc:
        return _json_error(str(exc))
    return JsonResponse({
        'code': 0, 'message': '受众已构建',
        'data': {
            'member_count': len(members),
            'suppressed_count': sum(member.status == 'suppressed' for member in members),
        },
    })


@login_required
@require_POST
def crm_campaign_queue_delivery(request, pk):
    try:
        campaign = _scoped_campaign_or_404(request.user, pk)
        queued = queue_campaign_delivery(campaign=campaign, actor=request.user)
    except Http404:
        return _json_error('营销活动不存在或无权访问', status=404)
    except ValidationError as exc:
        return _json_error(str(exc))
    return JsonResponse({
        'code': 0, 'message': '投递已进入队列',
        'data': {'queued_count': len(queued)},
    })


def _can_edit_customer(user, customer):
    if user.is_superuser or customer.belong_uid == user.id or customer.principal_id == user.id:
        return True
    return customer.crm_team_members.filter(
        user=user, can_edit=True, deleted_at__isnull=True
    ).exists()


@login_required
@require_POST
def crm_customer_merge(request, pk):
    data, error = _parse_json(request)
    if error:
        return error
    try:
        primary_customer_id = _parse_positive_int(
            data.get('primary_customer_id'), 'primary_customer_id'
        )
        scoped = customer_scope(request.user)
        merged_customer = scoped.get(pk=pk)
        primary_customer = scoped.get(pk=primary_customer_id)
        if not (
            _can_edit_customer(request.user, merged_customer)
            and _can_edit_customer(request.user, primary_customer)
        ):
            return _json_error('无权合并所选客户', status=403)
        field_decisions = data.get('field_decisions') or {}
        if not isinstance(field_decisions, dict):
            raise ValueError('field_decisions 必须是对象')
        record = merge_customers(
            primary_customer=primary_customer,
            merged_customer=merged_customer,
            actor=request.user,
            field_decisions=field_decisions,
        )
    except Customer.DoesNotExist:
        return _json_error('客户不存在或无权访问', status=404)
    except (ValidationError, ValueError) as exc:
        return _json_error(str(exc))
    return JsonResponse({
        'code': 0,
        'message': '客户合并完成',
        'data': {
            'merge_record_id': record.id,
            'primary_customer_id': record.primary_customer_id,
            'merged_customer_id': record.merged_customer_id,
            'relation_counts': record.relation_counts,
        },
    })


@login_required
@require_GET
def crm_customer_export(request):
    try:
        content, audit = export_customers_csv(
            user=request.user,
            purpose=request.GET.get('purpose', ''),
            reveal_sensitive=request.GET.get('reveal_sensitive') == '1',
            request_id=request.headers.get('X-Request-ID', ''),
        )
    except ValidationError as exc:
        return _json_error(str(exc))
    except PermissionDenied:
        return _json_error('无权导出客户敏感字段', status=403)
    response = HttpResponse(content, content_type='text/csv; charset=utf-8')
    response['Content-Disposition'] = 'attachment; filename="crm-customers.csv"'
    response['X-CRM-Export-Audit-ID'] = str(audit.id)
    return response


@login_required
@require_GET
def crm_opportunity_list(request):
    pipelines = SalesPipeline.objects.filter(deleted_at__isnull=True, is_active=True).order_by('sort_order', 'id')
    return render(request, 'customer/opportunity_list.html', {
        'pipelines': pipelines,
        'selected_pipeline_id': request.GET.get('pipeline_id', ''),
    })


@login_required
@require_GET
def crm_opportunity_list_data(request):
    queryset = opportunity_scope(request.user).select_related(
        'customer', 'owner', 'pipeline', 'stage'
    )
    pipeline_id = request.GET.get('pipeline_id', '').strip()
    if pipeline_id:
        if not pipeline_id.isdigit():
            return _json_error('pipeline_id 必须是正整数')
        queryset = queryset.filter(pipeline_id=int(pipeline_id))
    query = request.GET.get('q', '').strip()
    if query:
        queryset = queryset.filter(
            Q(name__icontains=query) | Q(customer__name__icontains=query)
            | Q(owner__name__icontains=query)
        )
    try:
        page = max(int(request.GET.get('page', 1)), 1)
        limit = min(max(int(request.GET.get('limit', 50)), 1), 100)
    except (TypeError, ValueError):
        return _json_error('分页参数无效')
    count = queryset.count()
    rows = list(queryset[(page - 1) * limit:page * limit])
    stage_queryset = OpportunityStage.objects.filter(
        deleted_at__isnull=True,
        pipeline__deleted_at__isnull=True,
        pipeline__is_active=True,
    ).select_related('pipeline').order_by('pipeline_id', 'sort_order', 'id')
    if pipeline_id:
        stage_queryset = stage_queryset.filter(pipeline_id=int(pipeline_id))
    grouped = {}
    for opportunity in rows:
        grouped.setdefault(opportunity.stage_id, []).append(_serialize_opportunity(opportunity, include_risks=True))
    stages = [
        {
            'id': stage.id,
            'name': stage.name,
            'stage_type': stage.stage_type,
            'probability': str(stage.probability),
            'opportunities': grouped.get(stage.id, []),
        }
        for stage in stage_queryset
    ]
    return JsonResponse({
        'code': 0,
        'message': '',
        'count': count,
        'data': [_serialize_opportunity(opportunity, include_risks=True) for opportunity in rows],
        'stages': stages,
    })


@login_required
@require_GET
def crm_opportunity_detail(request, pk):
    opportunity = _scoped_opportunity_or_404(request.user, pk)
    activities = SalesActivity.active.filter(opportunity_id=opportunity.id).select_related('owner')
    legacy_followups = FollowRecord.objects.filter(
        customer_id=opportunity.customer_id, delete_time=0
    ).select_related('follow_user')[:50]
    return render(request, 'customer/crm/opportunity_detail.html', {
        'opportunity': opportunity,
        'risk_signals': opportunity_risk_signals(opportunity),
        'stage_history': opportunity.stage_history.select_related('from_stage', 'to_stage', 'changed_by')[:50],
        'activities': activities[:50],
        'legacy_followups': legacy_followups,
        'tasks': _task_scope(request.user).filter(opportunity_id=opportunity.id)[:50],
        'stages': OpportunityStage.objects.filter(
            pipeline_id=opportunity.pipeline_id, deleted_at__isnull=True
        ).order_by('sort_order', 'id'),
    })


@login_required
@require_POST
def crm_opportunity_stage_move(request, pk):
    data, error = _parse_json(request)
    if error:
        return error
    try:
        target_stage_id = _parse_positive_int(data.get('stage_id'), 'stage_id')
        version = _parse_positive_int(data.get('version'), 'version')
        expected_close_date = data.get('expected_close_date')
        if expected_close_date:
            from datetime import date
            expected_close_date = date.fromisoformat(expected_close_date)
        opportunity = _scoped_opportunity_or_404(request.user, pk)
        target_stage = OpportunityStage.objects.get(pk=target_stage_id, deleted_at__isnull=True)
        updated = transition_opportunity(
            opportunity.id,
            target_stage=target_stage,
            expected_version=version,
            actor=request.user,
            reason=str(data.get('reason') or '').strip(),
            expected_close_date=expected_close_date,
        )
    except Http404:
        return _json_error('商机不存在或无权访问', status=404)
    except OpportunityStage.DoesNotExist:
        return _json_error('目标阶段不存在', status=404)
    except OptimisticLockError as exc:
        return _json_error(str(exc), status=409)
    except (OpportunityLifecycleError, ValueError, ValidationError) as exc:
        return _json_error(str(exc))
    return JsonResponse({'code': 0, 'message': '商机阶段已更新', 'data': _serialize_opportunity(updated, include_risks=True)})


@login_required
@require_GET
def crm_activity_task_center(request):
    status = request.GET.get('status', '').strip()
    tasks = _task_scope(request.user).select_related('customer', 'opportunity', 'owner')
    if status in dict(SalesTask.STATUS_CHOICES):
        tasks = tasks.filter(status=status)
    if request.GET.get('overdue') == '1':
        tasks = tasks.filter(status__in=('pending', 'in_progress'), due_at__lt=timezone.now())
    opportunities = opportunity_scope(request.user).select_related('customer').order_by('-updated_at')
    return render(request, 'customer/crm/activity_task_center.html', {
        'tasks': tasks[:100],
        'activities': SalesActivity.active.filter(
            Q(opportunity_id__in=opportunities.values_list('id', flat=True))
            | Q(fieldvisit__isnull=False, customer__in=customer_scope(request.user))
        ).select_related('customer', 'opportunity', 'owner')[:100],
        'opportunities': opportunities[:100],
        'task_statuses': SalesTask.STATUS_CHOICES,
        'activity_types': SalesActivity.ACTIVITY_TYPES,
    })


@login_required
@require_POST
def crm_activity_create(request):
    data, error = _parse_json(request)
    if error:
        return error
    try:
        opportunity_id = _parse_positive_int(data.get('opportunity_id'), 'opportunity_id')
        opportunity = _scoped_opportunity_or_404(request.user, opportunity_id)
        activity_type = str(data.get('activity_type') or '').strip()
        if activity_type not in dict(SalesActivity.ACTIVITY_TYPES):
            raise ValueError('活动类型无效')
        subject = str(data.get('subject') or '').strip()
        if not subject:
            raise ValueError('活动主题不能为空')
        occurred_at = _parse_optional_datetime(data.get('occurred_at'), '发生时间') or timezone.now()
        duration_minutes = int(data.get('duration_minutes') or 0)
        if duration_minutes < 0:
            raise ValueError('活动时长不能小于零')
    except Http404:
        return _json_error('商机不存在或无权访问', status=404)
    except ValueError as exc:
        return _json_error(str(exc))
    with transaction.atomic():
        activity = SalesActivity.objects.create(
            opportunity=opportunity,
            customer=opportunity.customer,
            activity_type=activity_type,
            subject=subject,
            content=str(data.get('content') or '').strip(),
            occurred_at=occurred_at,
            duration_minutes=duration_minutes,
            owner=request.user,
            created_by=request.user,
        )
        _record_activity_audit(
            actor=request.user, action='sales_activity_created', object_id=activity.id,
            after_data={'opportunity_id': opportunity.id, 'activity_type': activity_type},
        )
        publish_event(
            event_type='sales_activity.created', aggregate_type='crm.sales_activity',
            aggregate_id=str(activity.id), idempotency_key=f'sales_activity.created:{activity.id}',
            payload={'activity_id': activity.id, 'opportunity_id': opportunity.id},
        )
    return JsonResponse({'code': 0, 'message': '活动已记录', 'data': {'id': activity.id}}, status=201)


@login_required
@require_POST
def crm_task_create(request):
    data, error = _parse_json(request)
    if error:
        return error
    try:
        opportunity_id = _parse_positive_int(data.get('opportunity_id'), 'opportunity_id')
        opportunity = _scoped_opportunity_or_404(request.user, opportunity_id)
        title = str(data.get('title') or '').strip()
        if not title:
            raise ValueError('任务标题不能为空')
        priority = str(data.get('priority') or 'normal').strip()
        if priority not in dict(SalesTask.PRIORITY_CHOICES):
            raise ValueError('任务优先级无效')
        due_at = _parse_optional_datetime(data.get('due_at'), '截止时间')
    except Http404:
        return _json_error('商机不存在或无权访问', status=404)
    except ValueError as exc:
        return _json_error(str(exc))
    with transaction.atomic():
        task = SalesTask.objects.create(
            title=title, description=str(data.get('description') or '').strip(),
            priority=priority, due_at=due_at, owner=request.user, created_by=request.user,
            customer=opportunity.customer, opportunity=opportunity,
        )
        CRMAuditLog.objects.create(
            actor=request.user, object_type='crm.sales_task', object_id=str(task.id),
            action='sales_task_created', after_data={'opportunity_id': opportunity.id, 'priority': priority},
            source='crm.workbench',
        )
        publish_event(
            event_type='sales_task.created', aggregate_type='crm.sales_task',
            aggregate_id=str(task.id), idempotency_key=f'sales_task.created:{task.id}',
            payload={'task_id': task.id, 'opportunity_id': opportunity.id},
        )
    return JsonResponse({'code': 0, 'message': '任务已创建', 'data': {'id': task.id}}, status=201)


@login_required
@require_POST
def crm_task_complete(request, pk):
    data, error = _parse_json(request)
    if error:
        return error
    with transaction.atomic():
        task = _task_scope(request.user).select_for_update().filter(pk=pk).first()
        if task is None:
            return _json_error('任务不存在或无权访问', status=404)
        if task.status == 'cancelled':
            return _json_error('已取消任务不能完成')
        if task.status != 'completed':
            task.status = 'completed'
            task.completed_at = timezone.now()
            task.result = str(data.get('result') or '').strip()
            task.save(update_fields=['status', 'completed_at', 'result', 'updated_at'])
            CRMAuditLog.objects.create(
                actor=request.user, object_type='crm.sales_task', object_id=str(task.id),
                action='sales_task_completed', after_data={'result': task.result}, source='crm.workbench',
            )
            publish_event(
                event_type='sales_task.completed', aggregate_type='crm.sales_task',
                aggregate_id=str(task.id), idempotency_key=f'sales_task.completed:{task.id}',
                payload={'task_id': task.id, 'opportunity_id': task.opportunity_id},
            )
    return JsonResponse({'code': 0, 'message': '任务已完成', 'data': {'id': task.id, 'status': task.status}})


@login_required
@require_GET
def crm_quote_list(request):
    quotes = _quote_scope(request.user).select_related('opportunity', 'customer').order_by('-created_at')
    status = request.GET.get('status', '').strip()
    if status in dict(Quote.STATUS_CHOICES):
        quotes = quotes.filter(status=status)
    return render(request, 'customer/crm/quote_list.html', {
        'quotes': quotes[:200],
        'quote_statuses': Quote.STATUS_CHOICES,
        'selected_status': status,
        'opportunities': opportunity_scope(request.user).select_related('customer').order_by('-updated_at')[:100],
    })


@login_required
@require_http_methods(['GET', 'POST'])
def crm_quote_create(request):
    if request.method == 'GET':
        return render(request, 'customer/crm/quote_form.html', {
            'form': QuoteForm(),
            'opportunities': opportunity_scope(request.user).select_related('customer').order_by('-updated_at')[:100],
            'selected_opportunity_id': request.GET.get('opportunity_id', ''),
        })
    form = QuoteForm(request.POST)
    try:
        opportunity_id = _parse_positive_int(request.POST.get('opportunity_id'), 'opportunity_id')
        _scoped_opportunity_or_404(request.user, opportunity_id)
    except (ValueError, Http404) as exc:
        return _json_error(str(exc), status=404 if isinstance(exc, Http404) else 400)
    if not form.is_valid():
        return _json_error('请检查表单内容', errors=_form_errors(form))
    try:
        quote = create_quote(
            opportunity_id, actor=request.user, valid_until=form.cleaned_data['valid_until'],
            currency=form.cleaned_data['currency'], terms=form.cleaned_data['terms'], notes=form.cleaned_data['notes'],
        )
    except QuoteLifecycleError as exc:
        return _json_error(str(exc))
    return JsonResponse({'code': 0, 'message': '报价草稿已创建', 'data': {'id': quote.id}}, status=201)


@login_required
@require_GET
def crm_quote_detail(request, pk):
    quote = _scoped_quote_or_404(request.user, pk)
    return render(request, 'customer/crm/quote_detail.html', {
        'quote': quote,
        'lines': quote.lines.filter(deleted_at__isnull=True).order_by('line_no', 'id'),
        'versions': quote.versions.select_related('created_by').all(),
        'audit_logs': CRMAuditLog.objects.filter(
            object_type='crm.quote', object_id=str(quote.id)
        ).select_related('actor')[:50],
    })


@login_required
@require_POST
def crm_quote_add_line(request, pk):
    data, error = _parse_json(request)
    if error:
        return error
    try:
        _scoped_quote_or_404(request.user, pk)
        line = add_quote_line(pk, actor=request.user, **data)
    except Http404:
        return _json_error('报价不存在或无权访问', status=404)
    except (QuoteLifecycleError, TypeError, ValueError) as exc:
        return _json_error(str(exc))
    return JsonResponse({'code': 0, 'message': '报价明细已添加', 'data': {'id': line.id, 'line_total': str(line.line_total)}}, status=201)


def _quote_action_response(request, pk, action):
    try:
        _scoped_quote_or_404(request.user, pk)
        if action == 'submit':
            quote = submit_quote(pk, actor=request.user)
            return JsonResponse({'code': 0, 'message': '报价已提交审批', 'data': _serialize_quote(quote)})
        if action == 'approve':
            quote = approve_quote(pk, actor=request.user)
            return JsonResponse({'code': 0, 'message': '报价已审批', 'data': _serialize_quote(quote)})
        if action == 'reject':
            data, error = _parse_json(request)
            if error:
                return error
            quote = reject_quote(pk, actor=request.user, reason=data.get('reason', ''))
            return JsonResponse({'code': 0, 'message': '报价已驳回', 'data': _serialize_quote(quote)})
        if action == 'accept':
            quote = accept_quote(pk, actor=request.user)
            return JsonResponse({'code': 0, 'message': '客户接受状态已记录', 'data': _serialize_quote(quote)})
        if action == 'revise':
            quote = revise_rejected_quote(pk, actor=request.user)
            return JsonResponse({'code': 0, 'message': '已创建新的报价修订版本', 'data': _serialize_quote(quote)})
        contract, order = convert_accepted_quote(pk, actor=request.user)
        return JsonResponse({'code': 0, 'message': '已转化合同和订单', 'data': {'contract_id': contract.id, 'order_id': order.id}})
    except Http404:
        return _json_error('报价不存在或无权访问', status=404)
    except QuoteLifecycleError as exc:
        return _json_error(str(exc))


@login_required
@require_POST
def crm_quote_submit(request, pk):
    return _quote_action_response(request, pk, 'submit')


@login_required
@require_POST
def crm_quote_approve(request, pk):
    return _quote_action_response(request, pk, 'approve')


@login_required
@require_POST
def crm_quote_reject(request, pk):
    return _quote_action_response(request, pk, 'reject')


@login_required
@require_POST
def crm_quote_accept(request, pk):
    return _quote_action_response(request, pk, 'accept')


@login_required
@require_POST
def crm_quote_revise(request, pk):
    return _quote_action_response(request, pk, 'revise')


@login_required
@require_POST
def crm_quote_convert(request, pk):
    return _quote_action_response(request, pk, 'convert')


def _crm_date_filters(request):
    values = {}
    for name in ('start_date', 'end_date'):
        raw = request.GET.get(name, '').strip()
        if raw:
            parsed = parse_date(raw)
            if parsed is None:
                raise ValueError(f'{name} 必须使用 YYYY-MM-DD 格式')
            values[name] = parsed
    if values.get('start_date') and values.get('end_date') and values['start_date'] > values['end_date']:
        raise ValueError('开始日期不能晚于结束日期')
    return values


@login_required
@require_GET
def crm_dashboard(request):
    query = request.GET.urlencode()
    target = reverse('customer:crm_workbench')
    if query:
        target = f'{target}?{query}'
    return redirect(target)


@login_required
@require_GET
def crm_forecast(request):
    raw_date = request.GET.get('snapshot_date', '').strip()
    snapshot_date = parse_date(raw_date) if raw_date else None
    if raw_date and snapshot_date is None:
        return _json_error('snapshot_date 必须使用 YYYY-MM-DD 格式')
    visible_opportunities = opportunity_scope(request.user)
    snapshots = ForecastSnapshot.objects.filter(opportunity__in=visible_opportunities).select_related(
        'opportunity', 'opportunity__customer', 'stage', 'owner'
    )
    if snapshot_date:
        snapshots = snapshots.filter(snapshot_date=snapshot_date)
    latest_date = snapshots.order_by('-snapshot_date').values_list('snapshot_date', flat=True).first()
    if not snapshot_date and latest_date:
        snapshots = snapshots.filter(snapshot_date=latest_date)
    return render(request, 'customer/crm/forecast.html', {
        'snapshots': snapshots.order_by('-weighted_amount', 'opportunity_id')[:500],
        'snapshot_date': snapshot_date or latest_date,
    })
