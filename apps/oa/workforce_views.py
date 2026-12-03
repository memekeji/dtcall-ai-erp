import csv
from datetime import date, timedelta
from uuid import UUID

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth import get_user_model
from django.core.exceptions import ObjectDoesNotExist, ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Prefetch, Q
from django.http import Http404, HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from apps.crm.models import MobileActivityEvidence
from apps.disk.models import DiskFile
from apps.user.department_scope import filter_employees_by_department

from . import workforce as service
from .models import AttendanceDay, AttendanceRule, FieldVisit, VisitorAppointment, VisitorRestriction
from .workforce_forms import CorrectionForm, RestrictionForm, RuleForm, ShiftForm, VisitForm, VisitorForm


SECTIONS = {
    'attendance': ('我的考勤', 'view_attendance'),
    'attendance/manage': ('排班与日结', 'manage_attendance'),
    'visits': ('外出拜访', 'view_field_visits'),
    'visits/manage': ('外勤审核', 'manage_field_visits'),
    'visitors': ('访客预约', 'view_visitors'),
    'visitors/desk': ('访客前台', 'operate_visitors'),
    'visitors/manage': ('访客管理', 'manage_visitors'),
}


def section_url(section):
    return reverse('workforce_' + section.replace('/', '_'))


def checked(form):
    if not form.is_valid():
        raise ValidationError([f'{form.fields[key].label if key in form.fields else ""} {error}'
                               for key, errors in form.errors.items() for error in errors])
    return form.cleaned_data


def text(post, key, limit, required=True):
    value = post.get(key, '').strip()
    if len(value) > limit or (required and not value):
        raise ValidationError(f'请填写有效内容，最多 {limit} 字')
    return value


def attendance_rows(user, manage):
    rows = AttendanceDay.objects.select_related('employee').prefetch_related('punches', 'corrections__approval')
    return service.department_scope(rows, user) if manage else rows.filter(employee=user)


def visit_rows(user, manage):
    rows = FieldVisit.objects.select_related('employee', 'approval', 'activity').prefetch_related(
        'attachments', Prefetch('activity__mobile_evidence',
                                queryset=MobileActivityEvidence.objects.filter(evidence_type='checkin'),
                                to_attr='checkin_evidence'),
    )
    return service.department_scope(rows, user) if manage else rows.filter(employee=user)


def visitor_rows(user, section):
    rows = VisitorAppointment.objects.select_related('host', 'approval', 'meeting__room', 'schedule')
    if section.endswith('/desk'):
        return rows
    if section.endswith('/manage'):
        return service.department_scope(rows, user)
    return rows.filter(Q(host=user) | Q(created_by=user))


def export_visitors(rows):
    response = HttpResponse('\ufeff', content_type='text/csv; charset=utf-8')
    response['Content-Disposition'] = 'attachment; filename="visitor-register.csv"'
    writer = csv.writer(response)
    writer.writerow(('预约编号', '访客', '联系方式后四位', '被访人', '事由', '预计到访', '预计离场', '状态', '到访时间', '离场时间'))

    def cell(value):
        if hasattr(value, 'tzinfo'):
            value = service.local_time(value).strftime('%Y-%m-%d %H:%M:%S')
        value = str(value if value is not None else '')
        return "'" + value if value.lstrip().startswith(('=', '+', '-', '@')) or value.startswith(('\t', '\r', '\n')) else value

    for row in rows.iterator(chunk_size=500):
        writer.writerow(map(cell, (row.reference, row.visitor_name, row.masked_phone, row.host, row.purpose,
                                   row.starts_at, row.ends_at, row.get_status_display(), row.arrived_at, row.departed_at)))
    return response


def attendance_action(request, section, action):
    user, post = request.user, request.POST
    if section == 'attendance':
        if action == 'punch':
            device_at = forms.DateTimeField(required=False).clean(post.get('device_at'))
            item = service.punch(post.get('id'), user, post.get('kind'), post.get('latitude'),
                                 post.get('longitude'), post.get('accuracy'), device_at)
            return f'已记录{item.get_kind_display()}' + (f'，待审核：{item.anomaly}' if item.anomaly else '')
        if action == 'correct':
            service.request_correction(post.get('id'), user, **checked(CorrectionForm(post)))
            return '补卡申请已提交'
    elif action == 'rule':
        service.require(user, 'configure_attendance')
        instance = AttendanceRule.objects.get(pk=post['id']) if post.get('id') else None
        form = RuleForm(post, instance=instance)
        checked(form)
        form.save()
        return '班次规则已保存，已有排班保留原规则快照'
    elif action == 'schedule':
        data = checked(ShiftForm(user, post))
        users = [data['employee']] if data['employee'] else list(filter_employees_by_department(
            get_user_model().objects.filter(status=1, is_active=True, did=data['department'].pk), user).order_by('pk')[:201])
        if not users or len(users) > 200:
            raise ValidationError('所选部门没有可排班员工，或超过一次 200 人的排班上限')
        for employee in users:
            for offset in range((data['end'] - data['start']).days + 1):
                service.assign_shift(employee, data['start'] + timedelta(days=offset), data['rule'], data['rest'])
        return '排班已保存'
    elif action == 'settle':
        service.settle_day(post.get('id'), user, text(post, 'note', 300, required=False))
        return '日结已审核并锁定'
    raise Http404


def visit_action(request, section, action):
    user, post = request.user, request.POST
    if section == 'visits/manage' and action == 'review':
        if post.get('accepted') not in ('yes', 'no'):
            raise ValidationError('请选择审核结果')
        service.review_visit(post.get('id'), user, post['accepted'] == 'yes', text(post, 'note', 300))
        return '外勤审核已保存'
    if action == 'create':
        form = VisitForm(user, post, customer_id=post.get('customer'), assign=section == 'visits/manage')
        data = checked(form)
        item = form.save(commit=False)
        item.employee = data.get('assignee') or user
        item.department_id = item.employee.did or 0
        item.customer_name = item.customer.name
        item.save()
        if data['needs_approval']:
            service.submit_workforce_approval(item, 'field_visit', item.employee)
        return '拜访计划已创建'
    if section != 'visits':
        raise Http404
    if action == 'checkin':
        service.visit_checkin(post.get('id'), user, post.get('latitude'), post.get('longitude'), post.get('accuracy'))
        return '拜访已签到，CRM 销售活动已记录'
    if action == 'finish':
        ids = post.getlist('attachments')
        if len(ids) > 10 or any(not valid_id(value) for value in ids):
            raise ValidationError('最多关联 10 个本人网盘文件')
        attachments = list(DiskFile.objects.filter(pk__in=ids, owner=user, delete_time__isnull=True))
        if len(attachments) != len(set(ids)):
            raise ValidationError('存在不可关联的网盘文件')
        service.finish_visit(post.get('id'), user, text(post, 'result', 2000),
                             text(post, 'next_step', 300, required=False), attachments)
        return '拜访结果已同步至 CRM，等待外勤审核'
    if action == 'cancel':
        item = FieldVisit.objects.select_for_update().get(pk=post.get('id'), employee=user)
        if item.activity_id or item.reviewed_at or (item.approval_id and item.approval.status == 1):
            raise ValidationError('已签到或审批中的计划不能取消，请先撤回审批')
        if not item.cancelled_at:
            item.cancelled_at = timezone.now()
            item.save(update_fields=['cancelled_at'])
        return '拜访计划已取消'
    raise Http404


def visitor_action(request, section, action):
    user, post = request.user, request.POST
    if action == 'create' and section in ('visitors', 'visitors/desk'):
        form = VisitorForm(user, post)
        data = checked(form)
        item = form.save(commit=False)
        item.created_by = user
        item.department_id = item.host.did or 0
        if service.visitor_is_restricted(item):
            raise ValidationError('该访客受访问限制')
        item.save()
        if data['needs_approval']:
            service.submit_workforce_approval(item, 'visitor_appointment', user)
        return f'预约已建立，编号 {item.reference}'
    if action in ('confirmed', 'cancelled') and section != 'visitors':
        raise Http404
    if action in ('arrived', 'departed') and section != 'visitors/desk':
        raise Http404
    if action in ('confirmed', 'cancelled', 'arrived', 'departed'):
        service.transition_visitor(post.get('id'), user, action)
        return '预约状态已更新'
    if section == 'visitors/manage' and action in ('restrict', 'lift'):
        service.require(user, 'restrict_visitors')
        if action == 'lift':
            VisitorRestriction.objects.filter(pk=post.get('id'), active=True).update(active=False)
        else:
            data = checked(RestrictionForm(post))
            VisitorRestriction.objects.update_or_create(visitor_name=data['visitor_name'], phone=data['phone'], defaults={
                'active': True, 'reason': data['reason'], 'created_by': user,
            })
        return '访客访问限制已更新'
    raise Http404


@login_required
@require_http_methods(['GET', 'POST'])
@never_cache
def workforce(request, section):
    title, permission = SECTIONS[section]
    service.require(request.user, permission)
    group = section.split('/')[0]
    if request.method == 'POST':
        try:
            with transaction.atomic():
                handler = {'attendance': attendance_action, 'visits': visit_action, 'visitors': visitor_action}[group]
                message = handler(request, section, request.POST.get('action'))
        except ObjectDoesNotExist as exc:
            raise Http404 from exc
        except (ValidationError, ValueError) as exc:
            messages.error(request, '；'.join(exc.messages) if isinstance(exc, ValidationError) else '提交内容无效')
        else:
            messages.success(request, message)
        url = section_url(section)
        query = request.GET.copy()
        query.pop('export', None)
        if query:
            url += '?' + query.urlencode()
        return redirect(url)

    user = request.user
    status = request.GET.get('status', '')
    context = {'title': title, 'section': section, 'group': group, 'now': timezone.now(),
               'management': '/' in section, 'page_url': section_url(section), 'status_filter': status}
    if group == 'attendance':
        manage = section.endswith('/manage')
        rows = attendance_rows(user, manage)
        if manage:
            context['status_choices'] = [('pending', '待日结'), ('settled', '已日结'), ('rest', '休息日')]
            if status == 'pending':
                rows = rows.filter(locked_at__isnull=True, rest=False, ends_at__lte=context['now'])
            elif status == 'settled':
                rows = rows.filter(locked_at__isnull=False)
            elif status == 'rest':
                rows = rows.filter(rest=True)
            context['shift_form'] = ShiftForm(user)
            if user.has_perm('user.configure_attendance'):
                selected = request.GET.get('rule')
                instance = AttendanceRule.objects.filter(pk=selected).first() if valid_id(selected) else None
                context.update(rule_form=RuleForm(instance=instance), rule_instance=instance,
                               rules=AttendanceRule.objects.order_by('name'))
    elif group == 'visits':
        rows = visit_rows(user, section.endswith('/manage'))
        customer = request.GET.get('customer')
        context['visit_form'] = VisitForm(user, customer_id=customer, assign=section == 'visits/manage')
        if valid_id(customer):
            context['visit_form'].initial['customer'] = customer
        if section == 'visits':
            context['own_files'] = DiskFile.objects.filter(owner=user, delete_time__isnull=True)[:50]
        else:
            context['status_choices'] = [('pending', '待审核'), ('reviewed', '已审核')]
            if status == 'pending':
                rows = rows.filter(finished_at__isnull=False, reviewed_at__isnull=True, cancelled_at__isnull=True)
            elif status == 'reviewed':
                rows = rows.filter(reviewed_at__isnull=False)
    else:
        rows = visitor_rows(user, section)
        context['status_choices'] = VisitorAppointment.Status.choices
        if status in VisitorAppointment.Status.values:
            rows = rows.filter(status=status)
        if section in ('visitors', 'visitors/desk'):
            context['visitor_form'] = VisitorForm(user)
        if section == 'visitors/manage':
            if user.has_perm('user.restrict_visitors'):
                context.update(restriction_form=RestrictionForm(), restrictions=VisitorRestriction.objects.filter(active=True).order_by('pk')[:100])
        reference = request.GET.get('reference', '').strip()
        if reference:
            try:
                rows = rows.filter(reference=UUID(reference))
            except ValueError:
                messages.error(request, '请输入完整的预约编号')
                rows = rows.none()
    if section == 'visitors/manage' and request.GET.get('export') == '1':
        service.require(user, 'export_visitors')
        return export_visitors(rows)
    if group != 'visitors' and request.GET.get('date'):
        try:
            selected_date = date.fromisoformat(request.GET['date'])
        except ValueError:
            messages.error(request, '日期格式无效')
            rows = rows.none()
        else:
            rows = rows.filter(**{('work_date' if group == 'attendance' else 'starts_at__date'): selected_date})
    page = Paginator(rows, 25).get_page(request.GET.get('page'))
    if section == 'attendance':
        for row in page.object_list:
            row.punch_window = row.starts_at - timedelta(hours=2) <= context['now'] <= row.ends_at + timedelta(hours=2)
            kinds = {punch.kind for punch in row.punches.all()}
            row.can_punch_in = 'in' not in kinds
            row.can_punch_out = 'out' not in kinds
            row.correction_form = CorrectionForm(auto_id=f'id_correction_{row.pk}_%s')
    if section == 'visits':
        for row in page.object_list:
            row.checkin_window = row.starts_at - timedelta(hours=1) <= context['now'] <= row.ends_at + timedelta(hours=2)
    context.update(page=page, rows=page.object_list)
    return render(request, 'oa/workforce.html', context)


def valid_id(value):
    value = str(value)
    return value.isascii() and value.isdecimal() and len(value) <= 18
