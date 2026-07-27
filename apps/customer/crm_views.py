import json

from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q
from django.http import Http404, JsonResponse
from django.shortcuts import render
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from apps.crm.models import CRMAuditLog, Lead
from apps.department.models import Department

from .crm.events import publish_event
from .crm.permissions import lead_scope
from .crm.services import (
    LeadLifecycleError,
    assign_lead,
    change_lead_status,
    convert_lead,
    find_lead_duplicates,
)
from .crm_forms import LeadForm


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

