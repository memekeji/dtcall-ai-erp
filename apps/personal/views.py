from django.shortcuts import render, get_object_or_404, redirect
from django.urls import reverse
from django.contrib.auth.decorators import login_required
import os
import logging
from django.conf import settings
from django.contrib import messages
from django.core import signing
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import FileResponse, JsonResponse, HttpResponse
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_POST
from datetime import datetime, timedelta
from docx import Document
from docx.shared import Inches, Pt
from docx.enum.text import WD_ALIGN_PARAGRAPH

from apps.disk.services import onlyoffice as onlyoffice_service
from apps.ai.services.business_result import build_business_ai_result
from apps.department.models import Department

from .models import (
    WorkRecord, WorkReport,
    PersonalNote, PersonalTask, PersonalContact, MeetingMinutes
)
from apps.oa.constants import MeetingTypeChoices
from .forms import (
    WorkRecordForm, WorkReportForm,
    PersonalNoteForm, PersonalTaskForm, PersonalContactForm, MeetingMinutesForm
)

logger = logging.getLogger(__name__)
PERSONAL_MINUTES_ONLYOFFICE_DOCUMENT_SALT = 'personal.minutes.onlyoffice.document'


@login_required
def work_record_list(request):
    """工作记录列表"""
    search = request.GET.get('search', '')
    work_type = request.GET.get('work_type', '')
    date_from = request.GET.get('date_from', '')
    date_to = request.GET.get('date_to', '')

    records = WorkRecord.objects.filter(user=request.user)

    if search:
        records = records.filter(
            Q(title__icontains=search) |
            Q(content__icontains=search)
        )

    if work_type:
        records = records.filter(work_type=work_type)

    if date_from:
        records = records.filter(work_date__gte=date_from)

    if date_to:
        records = records.filter(work_date__lte=date_to)

    records = records.order_by('-work_date', '-start_time')

    # 分页
    paginator = Paginator(records, 20)
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)

    context = {
        'page_obj': page_obj,
        'search': search,
        'work_type': work_type,
        'date_from': date_from,
        'date_to': date_to,
        'work_types': WorkRecord.WORK_TYPES,
    }
    return render(request, 'personal/record/list.html', context)


@login_required
def work_record_form(request, pk=None):
    """工作记录表单"""
    record = None
    is_drawer = request.GET.get('drawer') == '1'
    if pk:
        record = get_object_or_404(WorkRecord, pk=pk, user=request.user)

    if request.method == 'POST':
        form = WorkRecordForm(request.POST, instance=record)
        if form.is_valid():
            record = form.save(commit=False)
            record.user = request.user
            record.department_id = (
                Department.objects.filter(pk=request.user.did).values_list('pk', flat=True).first()
                if request.user.did else None
            )
            record.save()
            messages.success(request, '工作记录保存成功！')
            if is_drawer:
                context = {
                    'form': WorkRecordForm(instance=record),
                    'record': record,
                    'saved_success': True,
                    'is_drawer': is_drawer,
                }
                return render(request, 'personal/record/form.html', context)
            return redirect('personal:work_record_list')
    else:
        initial = {}
        date_param = request.GET.get('date')
        if date_param and not record:
            try:
                initial['work_date'] = datetime.strptime(
                    date_param, '%Y-%m-%d').date()
            except ValueError:
                pass
        form = WorkRecordForm(instance=record, initial=initial)

    context = {'form': form, 'record': record, 'is_drawer': is_drawer}
    return render(request, 'personal/record/form.html', context)


@login_required
def work_report_list(request):
    """工作汇报列表"""
    search = request.GET.get('search', '')
    report_type = request.GET.get('report_type', '')

    reports = WorkReport.objects.filter(
        Q(user=request.user) | Q(recipient_users=request.user) | Q(cc_users=request.user)
    ).distinct()

    if search:
        reports = reports.filter(title__icontains=search)

    if report_type:
        reports = reports.filter(report_type=report_type)

    reports = reports.order_by('-report_date')

    # 分页
    paginator = Paginator(reports, 20)
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)

    context = {
        'page_obj': page_obj,
        'search': search,
        'report_type': report_type,
        'report_types': WorkReport.REPORT_TYPES,
    }
    return render(request, 'personal/report/list.html', context)


@login_required
def work_report_form(request, pk=None):
    """工作汇报表单"""
    report = None
    if pk:
        report = get_object_or_404(WorkReport, pk=pk, user=request.user)

    if request.method == 'POST':
        form = WorkReportForm(request.POST, instance=report)
        if form.is_valid():
            report = form.save(commit=False)
            report.user = request.user
            report.department_id = getattr(request.user, 'did', 0) or None

            # 处理提交状态
            report.save()

            # 处理接收人
            recipient_ids = request.POST.getlist('recipient_users')
            cc_ids = request.POST.getlist('cc_users')
            if 'submit' in request.POST:
                from .services.report_workflow import submit_report
                try:
                    submit_report(report, request.user, reviewer_ids=recipient_ids, cc_user_ids=cc_ids)
                except ValueError as exc:
                    form.add_error('recipient_users', str(exc))
                    return render(request, 'personal/report/form.html', {'form': form, 'report': report})
            else:
                report.recipient_users.set(recipient_ids)
                report.cc_users.set(cc_ids)

            messages.success(request, '工作汇报保存成功！')
            return redirect('personal:work_report_list')
    else:
        form = WorkReportForm(instance=report)

    context = {'form': form, 'report': report}
    return render(request, 'personal/report/form.html', context)


@login_required
def note_list(request):
    """个人笔记列表"""
    search = request.GET.get('search', '')
    category = request.GET.get('category', '')

    notes = PersonalNote.objects.filter(user=request.user)

    if search:
        notes = notes.filter(
            Q(title__icontains=search) |
            Q(content__icontains=search) |
            Q(tags__icontains=search)
        )

    if category:
        notes = notes.filter(category=category)

    notes = notes.order_by('-is_important', '-updated_at')

    # 分页
    paginator = Paginator(notes, 20)
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)

    context = {
        'page_obj': page_obj,
        'search': search,
        'category': category,
        'categories': PersonalNote.CATEGORIES,
    }
    return render(request, 'personal/note/list.html', context)


@login_required
def note_form(request, pk=None):
    """个人笔记表单"""
    note = None
    if pk:
        note = get_object_or_404(PersonalNote, pk=pk, user=request.user)

    if request.method == 'POST':
        form = PersonalNoteForm(request.POST, instance=note)
        if form.is_valid():
            note = form.save(commit=False)
            note.user = request.user
            note.save()
            messages.success(request, '笔记保存成功！')
            return redirect('personal:note_list')
    else:
        form = PersonalNoteForm(instance=note)

    context = {'form': form, 'note': note}
    return render(request, 'personal/note/form.html', context)


@login_required
def task_list(request):
    """个人任务列表"""
    status = request.GET.get('status', '')
    priority = request.GET.get('priority', '')

    tasks = PersonalTask.objects.filter(user=request.user)

    if status:
        tasks = tasks.filter(status=status)

    if priority:
        tasks = tasks.filter(priority=priority)

    tasks = tasks.order_by('-priority', 'due_date')

    # 分页
    paginator = Paginator(tasks, 20)
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)

    context = {
        'page_obj': page_obj,
        'status': status,
        'priority': priority,
        'status_choices': PersonalTask.STATUS_CHOICES,
        'priority_choices': PersonalTask.PRIORITY_CHOICES,
    }
    return render(request, 'personal/task/list.html', context)


@login_required
def task_form(request, pk=None):
    """个人任务表单"""
    task = None
    if pk:
        task = get_object_or_404(PersonalTask, pk=pk, user=request.user)

    if request.method == 'POST':
        form = PersonalTaskForm(request.POST, instance=task)
        if form.is_valid():
            task = form.save(commit=False)
            task.user = request.user

            # 如果状态改为完成，设置完成时间
            if task.status == 'completed' and not task.completed_at:
                task.completed_at = timezone.now()

            task.save()
            messages.success(request, '任务保存成功！')
            return redirect('personal:task_list')
    else:
        form = PersonalTaskForm(instance=task)

    context = {'form': form, 'task': task}
    return render(request, 'personal/task/form.html', context)


@login_required
def contact_list(request):
    """个人通讯录列表"""
    search = request.GET.get('search', '')

    contacts = PersonalContact.objects.filter(user=request.user)

    if search:
        contacts = contacts.filter(
            Q(name__icontains=search) |
            Q(company__icontains=search) |
            Q(phone__icontains=search) |
            Q(mobile__icontains=search) |
            Q(email__icontains=search)
        )

    contacts = contacts.order_by('-is_important', 'name')

    # 分页
    paginator = Paginator(contacts, 20)
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)

    context = {
        'page_obj': page_obj,
        'search': search,
    }
    return render(request, 'personal/contact/list.html', context)


@login_required
def contact_form(request, pk=None):
    """个人通讯录表单"""
    contact = None
    if pk:
        contact = get_object_or_404(PersonalContact, pk=pk, user=request.user)

    if request.method == 'POST':
        form = PersonalContactForm(request.POST, instance=contact)
        if form.is_valid():
            contact = form.save(commit=False)
            contact.user = request.user
            contact.save()
            messages.success(request, '联系人保存成功！')
            return redirect('personal:contact_list')
    else:
        form = PersonalContactForm(instance=contact)

    context = {'form': form, 'contact': contact}
    return render(request, 'personal/contact/form.html', context)


@login_required
def contact_detail(request, pk):
    """个人通讯录联系人详情。"""
    contact = get_object_or_404(PersonalContact, pk=pk, user=request.user)
    return render(request, 'personal/contact/detail.html', {'contact': contact})


@login_required
@require_http_methods(["POST"])
def task_toggle_status(request, pk):
    """切换任务状态"""
    task = get_object_or_404(PersonalTask, pk=pk, user=request.user)

    if task.status == 'completed':
        task.status = 'todo'
        task.completed_at = None
        message = '任务已标记为待办'
    else:
        task.status = 'completed'
        task.completed_at = timezone.now()
        task.progress = 100
        message = '任务已标记为完成'

    task.save()

    return JsonResponse({
        'success': True,
        'message': message,
        'status': task.status
    })


@login_required
def dashboard(request):
    """个人办公首页"""
    today_records = (WorkRecord.objects.filter(user=request.user, work_date=timezone.now().date())
                     .order_by('start_time')[:5] if request.user.has_perm('user.view_work_calendar') else [])
    tasks = (PersonalTask.objects.filter(user=request.user)
             if request.user.has_perm('user.view_personal_task') else PersonalTask.objects.none())
    notes = (PersonalNote.objects.filter(user=request.user)
             if request.user.has_perm('user.view_personal_note') else PersonalNote.objects.none())

    # 待办任务
    pending = tasks.filter(status__in=['todo', 'in_progress'])
    pending_tasks = pending.order_by('-priority', 'due_date')[:5]

    # 最近笔记
    recent_notes = notes.order_by('-updated_at')[:5]

    # 统计数据
    stats = {
        'total_tasks': tasks.count(),
        'completed_tasks': tasks.filter(status='completed').count(),
        'pending_tasks': pending.count(),
        'total_notes': notes.count(),
    }

    context = {
        'today_records': today_records,
        'pending_tasks': pending_tasks,
        'recent_notes': recent_notes,
        'stats': stats,
    }
    return render(request, 'personal/dashboard.html', context)


@login_required
def work_record_delete(request, pk):
    """删除工作记录"""
    record = get_object_or_404(WorkRecord, pk=pk, user=request.user)
    if request.method == 'POST':
        record.delete()
        messages.success(request, '工作记录删除成功！')
        return redirect('personal:work_record_list')
    return render(request, 'personal/record/delete.html', {'record': record})


@login_required
def work_calendar(request):
    """工作日历"""
    year = int(request.GET.get('year', timezone.now().year))
    month = int(request.GET.get('month', timezone.now().month))

    # 获取当月的所有工作记录
    start_date = datetime(year, month, 1).date()
    if month == 12:
        end_date = datetime(year + 1, 1, 1).date()
    else:
        end_date = datetime(year, month + 1, 1).date()

    records = WorkRecord.objects.filter(
        user=request.user,
        work_date__gte=start_date,
        work_date__lt=end_date
    ).order_by('work_date')

    context = {
        'year': year,
        'month': month,
        'records': records,
    }
    return render(request, 'personal/record/calendar.html', context)


@login_required
def work_report_delete(request, pk):
    """删除工作汇报"""
    report = get_object_or_404(WorkReport, pk=pk, user=request.user)
    if request.method == 'POST':
        report.delete()
        messages.success(request, '工作汇报删除成功！')
        return redirect('personal:work_report_list')
    return render(request, 'personal/report/delete.html', {'report': report})


@login_required
def work_report_detail(request, pk):
    """工作汇报详情"""
    report = get_object_or_404(WorkReport, pk=pk)
    if not report.is_visible_to(request.user):
        from django.http import HttpResponseForbidden
        return HttpResponseForbidden('无权查看该工作汇报')
    context = {'report': report}
    return render(request, 'personal/report/detail.html', context)


@login_required
@require_POST
def work_report_ai_summary(request, pk):
    report = get_object_or_404(WorkReport, pk=pk)
    try:
        from .services.report_summary import generate_report_summary
        task = generate_report_summary(report, request.user)
        return JsonResponse({'success': True, 'summary': task.result['summary'], 'task_id': task.pk})
    except (PermissionError, ValueError) as exc:
        return JsonResponse({'success': False, 'message': str(exc)}, status=400)


@login_required
def note_delete(request, pk):
    """删除笔记"""
    note = get_object_or_404(PersonalNote, pk=pk, user=request.user)
    if request.method == 'POST':
        note.delete()
        messages.success(request, '笔记删除成功！')
        return redirect('personal:note_list')
    return render(request, 'personal/note/delete.html', {'note': note})


@login_required
def task_delete(request, pk):
    """删除任务"""
    task = get_object_or_404(PersonalTask, pk=pk, user=request.user)
    if request.method == 'POST':
        task.delete()
        messages.success(request, '任务删除成功！')
        return redirect('personal:task_list')
    return render(request, 'personal/task/delete.html', {'task': task})


@login_required
def contact_delete(request, pk):
    """删除联系人"""
    contact = get_object_or_404(PersonalContact, pk=pk, user=request.user)
    if request.method == 'POST':
        contact.delete()
        messages.success(request, '联系人删除成功！')
        return redirect('personal:contact_list')
    return render(request,
                  'personal/contact/delete.html',
                  {'contact': contact})


@login_required
def notice_list(request):
    """公告通知列表"""
    from apps.system.models import Notice
    from django.core.paginator import Paginator

    search = request.GET.get('search', '')
    notice_type = request.GET.get('notice_type', '')

    # 获取已发布的公告
    notices = Notice.objects.filter(is_published=True).select_related('author')

    if search:
        notices = notices.filter(
            Q(title__icontains=search) | Q(content__icontains=search)
        )

    if notice_type:
        notices = notices.filter(notice_type=notice_type)

    notices = notices.order_by('-is_top', '-publish_time')

    # 分页
    paginator = Paginator(notices, 10)
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)

    context = {
        'page_obj': page_obj,
        'search': search,
        'notice_type': notice_type,
    }
    return render(request, 'personal/notice/list.html', context)


@login_required
def news_list(request):
    """个人办公 - 公司新闻列表（只读）"""
    from apps.system.models import Notice
    from django.core.paginator import Paginator

    search = request.GET.get('search', '')

    # 获取已发布的公司新闻
    notices = Notice.objects.filter(
        notice_type='company',
        is_published=True
    ).select_related('author')

    if search:
        notices = notices.filter(
            Q(title__icontains=search) | Q(content__icontains=search)
        )

    notices = notices.order_by('-is_top', '-publish_time')

    # 分页
    paginator = Paginator(notices, 10)
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)

    context = {
        'page_obj': page_obj,
        'search': search,
    }
    return render(request, 'personal/news/list.html', context)


def _published_notice_detail(request, pk, notice_type=None):
    """Return the published notice payload used by personal read-only pages."""
    from apps.system.models import Notice

    filters = {'pk': pk, 'is_published': True}
    if notice_type:
        filters['notice_type'] = notice_type
    notice = get_object_or_404(
        Notice.objects.select_related('author'), **filters
    )
    return JsonResponse({
        'success': True,
        'data': {
            'title': notice.title,
            'content': notice.content,
            'notice_type': notice.get_notice_type_display(),
            'publish_time': notice.publish_time.strftime('%Y-%m-%d %H:%M') if notice.publish_time else '',
            'author': notice.author.name if notice.author else '',
            'expire_time': notice.expire_time.strftime('%Y-%m-%d %H:%M') if notice.expire_time else '',
        },
    })


@login_required
def notice_detail(request, pk):
    return _published_notice_detail(request, pk)


@login_required
def news_detail(request, pk):
    return _published_notice_detail(request, pk, notice_type='company')


@login_required
def minutes_list(request):
    """会议纪要列表"""
    search = request.GET.get('search', '')
    meeting_type = request.GET.get('meeting_type', '')
    date_from = request.GET.get('date_from', '')
    date_to = request.GET.get('date_to', '')

    minutes = MeetingMinutes.objects.filter(
        Q(user=request.user) | Q(is_public=True))

    if search:
        minutes = minutes.filter(
            Q(title__icontains=search) |
            Q(content__icontains=search) |
            Q(decisions__icontains=search)
        )

    if meeting_type:
        minutes = minutes.filter(meeting_type=meeting_type)

    if date_from:
        minutes = minutes.filter(meeting_date__date__gte=date_from)

    if date_to:
        minutes = minutes.filter(meeting_date__date__lte=date_to)

    minutes = minutes.order_by('-meeting_date')

    # 分页
    paginator = Paginator(minutes, 20)
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)

    context = {
        'page_obj': page_obj,
        'search': search,
        'meeting_type': meeting_type,
        'date_from': date_from,
        'date_to': date_to,
        'meeting_types': MeetingTypeChoices.choices,
    }
    return render(request, 'personal/minutes/list.html', context)


@login_required
def minutes_form(request, pk=None):
    """会议纪要表单处理"""
    # 检查是否有预约ID参数
    reservation_id = request.GET.get('reservation_id')

    # 获取或创建会议纪要对象
    minute = get_object_or_404(MeetingMinutes, pk=pk) if pk else None

    # 检查权限：只有创建者可以编辑
    if minute and minute.user != request.user:
        messages.error(request, '您没有权限编辑此会议纪要！')
        return redirect('personal:minutes_list')

    if request.method == 'POST':
        # 处理AI生成纪要请求
        if request.POST.get('generate_ai_minutes') == 'true':
            try:
                # 获取会议ID和预约ID
                meeting_id = request.POST.get('meeting_id')
                reservation_id = request.POST.get(
                    'reservation_id') or request.GET.get('reservation_id')

                # 如果会议ID为空但有预约ID，尝试基于预约ID创建或获取会议记录
                if not meeting_id and reservation_id:
                    try:
                        from apps.system.models import MeetingReservation
                        from apps.oa.models import MeetingRecord

                        # 获取预约记录
                        reservation = MeetingReservation.objects.get(
                            pk=reservation_id)

                        # 尝试查找关联的会议记录
                        meeting_record = MeetingRecord.objects.filter(
                            title=reservation.title,
                            meeting_date=reservation.start_time
                        ).first()

                        # 如果没有找到，创建新的会议记录
                        if not meeting_record:
                            meeting_room_name = reservation.meeting_room.name if reservation.meeting_room else ''
                            meeting_record = MeetingRecord.objects.create(
                                title=reservation.title,
                                meeting_date=reservation.start_time,
                                location=meeting_room_name,
                                host=reservation.organizer,
                                content=reservation.description or ''
                            )
                            # 添加参与者 - 确保正确处理ManyToMany关系
                            participants_list = list(
                                reservation.attendees.all())
                            if participants_list:
                                meeting_record.participants.set(
                                    participants_list)

                            import logging
                            logger = logging.getLogger(__name__)
                            logger.info(
                                f"AI生成时基于预约ID {reservation_id} 自动创建了会议记录 {meeting_record.id}")

                        # 使用自动创建或找到的会议记录ID
                        meeting_id = meeting_record.id
                        import logging
                        logger = logging.getLogger(__name__)
                        logger.info(
                            f"从预约ID {reservation_id} 关联到会议记录ID {meeting_id}")
                    except Exception as e:
                        import logging
                        logger = logging.getLogger(__name__)
                        logger.error(f"基于预约ID创建或获取会议记录失败: {str(e)}")
                        return JsonResponse(
                            {'code': 1, 'msg': '无法基于预约信息创建会议记录，请手动选择会议记录'})

                # 如果仍然没有会议ID，返回错误
                if not meeting_id:
                    return JsonResponse(
                        {'code': 1, 'msg': '会议ID不能为空，请先选择一个会议记录'})

                # 导入MeetingRecord模型
                from apps.oa.models import MeetingRecord

                # 尝试获取会议记录
                try:
                    meeting_record = MeetingRecord.objects.get(pk=meeting_id)
                    # 安全地检查用户权限：主持人、记录员或参与者
                    if not (meeting_record.host == request.user or
                            meeting_record.recorder == request.user or
                            meeting_record.participants.filter(id=request.user.id).exists()):
                        return JsonResponse(
                            {'code': 1, 'msg': '您没有权限为此会议生成纪要'})
                except MeetingRecord.DoesNotExist:
                    import logging
                    logger = logging.getLogger(__name__)
                    logger.error(
                        f"会议记录不存在：会议ID {meeting_id} 未找到对应的MeetingRecord")

                    # 检查是否可能是reservation_id，如果是，给出更友好的错误提示
                    if reservation_id and meeting_id == reservation_id:
                        return JsonResponse(
                            {'code': 1, 'msg': '未找到对应的会议记录。请注意：会议室预约ID和会议记录ID是不同的概念，请先创建会议记录，或者从会议记录页面进入纪要编辑'})
                    else:
                        # 检查是否有对应的会议室预约，提供更详细的提示
                        try:
                            from apps.system.models import MeetingReservation
                            reservation = MeetingReservation.objects.filter(
                                pk=meeting_id).first()
                            if reservation:
                                return JsonResponse(
                                    {'code': 1, 'msg': '您提供的ID似乎是会议室预约ID，而不是会议记录ID。请先基于此预约创建会议记录，然后再生成纪要'})
                        except Exception:
                            pass

                        return JsonResponse(
                            {'code': 1, 'msg': f'会议记录不存在：会议ID {meeting_id} 未找到，请确认您已选择了正确的会议记录'})

                # 处理音频文件上传
                audio_file = request.FILES.get('audio_file')
                audio_file_path = None

                if audio_file:
                    # 检查文件类型
                    import os
                    ext = os.path.splitext(audio_file.name)[1].lower()
                    allowed_extensions = [
                        '.mp3', '.wav', '.flac', '.ogg', '.aac']
                    if ext not in allowed_extensions:
                        return JsonResponse(
                            {'code': 1, 'msg': '不支持的音频格式，请上传mp3、wav、flac、ogg或aac格式'})

                    # 生成唯一文件名
                    timestamp = timezone.now().strftime('%Y%m%d%H%M%S')
                    filename = f"meeting_{meeting_id}_{timestamp}{ext}"

                    # 确保目录存在
                    from django.conf import settings
                    upload_dir = os.path.join(
                        settings.MEDIA_ROOT, 'meeting_recordings')
                    os.makedirs(upload_dir, exist_ok=True)

                    # 保存文件
                    file_path = os.path.join(upload_dir, filename)
                    with open(file_path, 'wb+') as destination:
                        for chunk in audio_file.chunks():
                            destination.write(chunk)

                    # 存储相对路径
                    audio_file_path = f"meeting_recordings/{filename}"
                elif meeting_record.attachments:
                    # 尝试从会议记录的附件中提取音频文件
                    import os
                    allowed_extensions = [
                        '.mp3', '.wav', '.flac', '.ogg', '.aac']
                    for attachment in meeting_record.attachments.split(','):
                        if any(attachment.lower().endswith(ext)
                               for ext in allowed_extensions):
                            audio_file_path = attachment
                            break

                if not audio_file_path:
                    return JsonResponse(
                        {'code': 1, 'msg': '请上传音频文件或选择已有音频的会议记录'})

                # 调用AI服务生成会议纪要
                try:
                    from apps.ai.utils.analysis_tools import default_meeting_analysis_tool

                    # 构建会议信息
                    meeting_data = {
                        'title': meeting_record.title,
                        'meeting_date': meeting_record.meeting_date.strftime('%Y-%m-%d %H:%M:%S') if meeting_record.meeting_date else '',
                        'anchor_id': meeting_record.host.id if meeting_record.host else '',
                        'anchor_name': meeting_record.host.name if meeting_record.host else '',
                        'recorder_id': meeting_record.recorder.id if meeting_record.recorder else '',
                        'recorder_name': meeting_record.recorder.name if meeting_record.recorder else '',
                        'meeting_address': meeting_record.location if meeting_record.location else '',
                        'meeting_content': meeting_record.content,
                        'resolutions': meeting_record.resolution,
                        'join_uids': ','.join([str(user.id) for user in meeting_record.participants.all()]) if meeting_record.participants.exists() else '',
                        'join_names': ','.join([user.name for user in meeting_record.participants.all()]) if meeting_record.participants.exists() else '',
                        'sign_uids': ','.join([str(user.id) for user in meeting_record.attendees.all()]) if meeting_record.attendees.exists() else '',
                        'sign_names': ','.join([user.name for user in meeting_record.attendees.all()]) if meeting_record.attendees.exists() else '',
                        'share_uids': ','.join([str(user.id) for user in meeting_record.shared_users.all()]) if meeting_record.shared_users.exists() else '',
                        'share_names': ','.join([user.name for user in meeting_record.shared_users.all()]) if meeting_record.shared_users.exists() else '',
                        'audio_file_path': audio_file_path
                    }

                    # 调用AI生成纪要
                    ai_result = default_meeting_analysis_tool.generate_meeting_minutes(
                        meeting_data)
                    normalized_result = build_business_ai_result(
                        ai_result,
                        scenario='personal_meeting_minutes_generation',
                        source_refs=[{'type': 'meeting', 'id': meeting_record.id}],
                        request=request,
                        raw_input={
                            'meeting_id': meeting_record.id,
                            'participant_count': meeting_record.participants.count(),
                            'has_audio': bool(audio_file_path),
                        },
                    )

                    return JsonResponse({'code': 0, 'data': normalized_result})
                except Exception as e:
                    import logging
                    logging.error(f"AI生成会议纪要失败: {str(e)}")
                    return JsonResponse(
                        {'code': 1, 'msg': f'生成会议纪要失败：{str(e)}'})
            except Exception as e:
                import logging
                logger = logging.getLogger(__name__)
                logger.error(f"处理请求时发生异常：{str(e)}")
                return JsonResponse({'code': 1, 'msg': f'处理请求失败：{str(e)}'})

        # 普通保存请求
        form = MeetingMinutesForm(request.POST, instance=minute)
        if form.is_valid():
            try:
                minute = form.save(commit=False)
                minute.user = request.user
                minute.recorder = request.user

                # 如果有会议ID参数，关联会议记录
                meeting_id = request.POST.get(
                    'meeting_id') or request.GET.get('meeting_id')
                if meeting_id:
                    try:
                        from apps.oa.models import MeetingRecord
                        meeting_record = MeetingRecord.objects.get(
                            pk=meeting_id)
                        minute.meeting_record = meeting_record
                    except MeetingRecord.DoesNotExist:
                        import logging
                        logger = logging.getLogger(__name__)
                        logger.warning(
                            f"会议记录不存在：会议ID {meeting_id} 未找到对应的MeetingRecord")

                minute.save()
                messages.success(request, '会议纪要保存成功！')
                return redirect('personal:minutes_list')
            except Exception as e:
                messages.error(request, f'保存会议纪要时出错：{str(e)}')
        else:
            # 显示表单错误信息
            for field, errors in form.errors.items():
                for error in errors:
                    messages.error(request, f'{field}: {error}')
    else:
        # 如果是新建会议纪要，设置默认值
        if not minute:
            now = timezone.now()
            initial = {
                'meeting_date': now.strftime('%Y-%m-%dT%H:%M'),
                'meeting_type': 'regular',
                'is_public': True
            }

            # 检查是否有会议ID参数，有则填充表单
            meeting_id = request.GET.get('meeting_id')
            if meeting_id:
                try:
                    # 从会议记录获取信息
                    from apps.oa.models import MeetingRecord
                    meeting_record = MeetingRecord.objects.get(pk=meeting_id)
                    # 填充表单初始值
                    initial.update({
                        'title': meeting_record.title,
                        'meeting_date': meeting_record.meeting_date.strftime('%Y-%m-%dT%H:%M'),
                        'location': meeting_record.location if meeting_record.location else '',
                        'host': meeting_record.host.name if meeting_record.host else '',
                        'attendees': ', '.join([user.name for user in meeting_record.participants.all()]) if meeting_record.participants.exists() else ''
                    })
                except MeetingRecord.DoesNotExist:
                    messages.warning(request, '未找到对应的会议记录，使用默认值创建')
            # 检查是否有预约ID参数，有则填充表单
            elif request.GET.get('reservation_id'):
                reservation_id = request.GET.get('reservation_id')
                try:
                    # 从会议室预约获取信息
                    from apps.system.models import MeetingReservation
                    reservation = MeetingReservation.objects.get(
                        pk=reservation_id)
                    # 安全地获取会议室名称，避免NoneType错误
                    meeting_room_name = reservation.meeting_room.name if reservation.meeting_room else ''

                    # 尝试查找是否已有基于此预约创建的会议记录
                    from apps.oa.models import MeetingRecord
                    meeting_record = MeetingRecord.objects.filter(
                        title=reservation.title, meeting_date=reservation.start_time).first()

                    # 如果没有找到关联的会议记录，自动创建一个
                    if not meeting_record:
                        meeting_record = MeetingRecord.objects.create(
                            title=reservation.title,
                            meeting_date=reservation.start_time,
                            meeting_end_time=reservation.end_time,
                            location=meeting_room_name,
                            host=reservation.organizer,
                            content=reservation.description or ''
                        )
                        # 添加参与者 - 确保正确处理ManyToMany关系
                        participants_list = list(reservation.attendees.all())
                        if participants_list:
                            meeting_record.participants.set(participants_list)

                        # 记录日志
                        import logging
                        logger = logging.getLogger(__name__)
                        logger.info(
                            f"基于预约ID {reservation_id} 自动创建了会议记录 {meeting_record.id}")

                        # 将自动创建的会议记录ID存储在会话中，以便后续使用
                        request.session['auto_created_meeting_id'] = meeting_record.id

                    try:
                        # 填充表单初始值
                        initial.update({
                            'title': reservation.title,
                            'meeting_date': reservation.start_time.strftime('%Y-%m-%dT%H:%M'),
                            'location': meeting_room_name,
                            'host': reservation.organizer.name if reservation.organizer else '',
                            'attendees': ', '.join([user.name for user in reservation.attendees.all()]) if reservation.attendees.exists() else '',
                            'meeting_id': meeting_record.id,  # 设置会议ID，确保AI生成功能可以使用
                            'content': f"本次会议使用{meeting_room_name}会议室，时间为{reservation.start_time.strftime('%Y-%m-%d %H:%M')}至{reservation.end_time.strftime('%H:%M')}"
                        })
                    except Exception as e:
                        # 记录具体错误信息以便调试
                        import logging
                        logging.error(f"填充会议室预约信息时出错: {str(e)}")
                        messages.warning(request, f'处理会议室预约信息时出现问题: {str(e)}')
                except MeetingReservation.DoesNotExist:
                    messages.warning(request, '未找到对应的会议室预约，使用默认值创建')
                except Exception as e:
                    # 更详细地捕获其他异常
                    import logging
                    logging.error(f"处理reservation_id时出错: {str(e)}")
                    messages.warning(request, f'处理会议室预约信息时出现错误: {str(e)}')

            form = MeetingMinutesForm(initial=initial)
        else:
            form = MeetingMinutesForm(instance=minute)

    # 获取可用的会议记录列表（只显示用户有权限的）
    from apps.oa.models import MeetingRecord
    user_meetings = MeetingRecord.objects.filter(
        Q(host=request.user) | Q(recorder=request.user) | Q(
            participants=request.user)
    ).order_by('-meeting_date')

    # 检查是否有预约ID参数并添加到上下文
    reservation_id = request.GET.get('reservation_id')
    context = {'form': form, 'minute': minute, 'user_meetings': user_meetings}
    if reservation_id:
        context['reservation_id'] = reservation_id

    # 检查是否有自动创建的会议ID，添加到上下文
    auto_meeting_id = request.session.get('auto_created_meeting_id')
    if auto_meeting_id:
        context['auto_meeting_id'] = auto_meeting_id
        # 移除会话中的临时存储
        del request.session['auto_created_meeting_id']
    return render(request, 'personal/minutes/form.html', context)


@login_required
def minutes_delete(request, pk):
    """删除会议纪要"""
    minute = get_object_or_404(MeetingMinutes, pk=pk)
    # 检查权限：只有创建者可以删除
    if minute.user != request.user:
        messages.error(request, '您没有权限删除此会议纪要！')
        return redirect('personal:minutes_list')

    if request.method == 'POST':
        minute.delete()
        messages.success(request, '会议纪要删除成功！')
        return redirect('personal:minutes_list')
    return render(request, 'personal/minutes/delete.html', {'minute': minute})


def _user_can_access_minutes(user, minutes):
    return minutes.user == user or minutes.is_public


def _get_minutes_preview_relative_path(minutes):
    return os.path.join(
        'generated',
        'meeting_minutes',
        str(minutes.id),
        'minutes_preview.docx',
    )


def _resolve_minutes_preview_path(minutes):
    relative_path = _get_minutes_preview_relative_path(minutes)
    absolute_path = os.path.realpath(os.path.join(settings.MEDIA_ROOT, relative_path))
    media_root = os.path.realpath(settings.MEDIA_ROOT)
    try:
        within_media_root = os.path.commonpath(
            [absolute_path, media_root]
        ) == media_root
    except ValueError:
        within_media_root = False
    if not within_media_root:
        raise ValueError('会议纪要预览路径非法')
    return relative_path.replace('\\', '/'), absolute_path


def _build_minutes_document(minutes):
    """构建会议纪要 Word 文档。"""
    doc = Document()

    sections = doc.sections
    for section in sections:
        section.top_margin = Inches(1.0)
        section.bottom_margin = Inches(1.0)
        section.left_margin = Inches(1.25)
        section.right_margin = Inches(1.25)

    header = doc.add_paragraph()
    header.alignment = WD_ALIGN_PARAGRAPH.CENTER

    logo_path = os.path.join(settings.STATIC_ROOT, 'img', 'rdf.png')
    if os.path.exists(logo_path):
        try:
            logo_run = header.add_run()
            logo_run.add_picture(logo_path, width=Inches(1.5))
        except BaseException:
            pass

    company_name = header.add_run('江苏瑞德丰精密技术股份有限公司')
    company_name.font.name = '微软雅黑'
    company_name.font.size = Pt(16)
    company_name.bold = True

    subtitle = doc.add_paragraph('会议纪要')
    subtitle.alignment = WD_ALIGN_PARAGRAPH.CENTER
    subtitle_run = subtitle.runs[0]
    subtitle_run.font.name = '微软雅黑'
    subtitle_run.font.size = Pt(14)
    subtitle_run.bold = True

    info_table = doc.add_table(rows=4, cols=4)
    info_table.style = 'Table Grid'
    info_table.cell(0, 0).text = '会议议题'
    info_table.cell(0, 1).text = minutes.title
    info_table.cell(0, 1).merge(info_table.cell(0, 2))
    info_table.cell(0, 3).text = '会议时间'

    meeting_date_str = minutes.meeting_date.strftime('%Y年%m月%d日 %H:%M')
    info_table.cell(1, 3).text = meeting_date_str
    info_table.cell(1, 0).text = '会议类型'
    meeting_type_dict = dict(MeetingTypeChoices.choices)
    info_table.cell(1, 1).text = meeting_type_dict.get(
        minutes.meeting_type,
        minutes.meeting_type,
    )
    info_table.cell(1, 1).merge(info_table.cell(1, 2))

    info_table.cell(2, 0).text = '参会人员'
    info_table.cell(2, 1).text = minutes.attendees or ''
    info_table.cell(2, 1).merge(info_table.cell(2, 2))
    info_table.cell(2, 3).text = '会议主持'
    info_table.cell(3, 3).text = minutes.host or ''

    for i in range(4):
        for col in [0, 3]:
            if info_table.cell(i, col).paragraphs and info_table.cell(i, col).paragraphs[0].runs:
                info_table.cell(i, col).paragraphs[0].runs[0].bold = True

    recorder_table = doc.add_table(rows=1, cols=4)
    recorder_table.style = 'Table Grid'
    recorder_table.cell(0, 0).text = '记录人：'
    recorder_table.cell(0, 1).text = minutes.recorder.name or minutes.recorder.username
    recorder_table.cell(0, 2).text = '审核人：'
    recorder_table.cell(0, 3).text = ''

    for col in [0, 2]:
        if recorder_table.cell(0, col).paragraphs and recorder_table.cell(0, col).paragraphs[0].runs:
            recorder_table.cell(0, col).paragraphs[0].runs[0].bold = True

    doc.add_paragraph()
    doc.add_paragraph('会议事项：')
    tasks_table = doc.add_table(rows=1, cols=5)
    tasks_table.style = 'Table Grid'
    tasks_table.cell(0, 0).text = 'No.'
    tasks_table.cell(0, 1).text = '会议事项（措施）'
    tasks_table.cell(0, 2).text = '责任人'
    tasks_table.cell(0, 3).text = '计划完成时间'
    tasks_table.cell(0, 4).text = '实际完成时间'

    for cell in tasks_table.rows[0].cells:
        if cell.paragraphs and cell.paragraphs[0].runs:
            cell.paragraphs[0].runs[0].bold = True

    items_source = minutes.decisions or getattr(minutes, 'action_items', None)
    if items_source:
        import re

        resolution_patterns = [
            r'(\d+)\.\s*(.+?)\s*-\s*决策内容\s*：\s*(.+?)\s*-\s*执行对象\s*：\s*(.+?)\s*-\s*目标\s*：\s*(.+?)(?=\n\d+\.|\Z)',
            r'(\d+)\.\s*(.+?)\s*\n-\s*决策内容\s*：\s*(.+?)\s*\n-\s*执行对象\s*：\s*(.+?)\s*\n-\s*目标\s*：\s*(.+?)(?=\n\d+\.|\Z)',
        ]

        resolutions = []
        for pattern in resolution_patterns:
            resolutions = re.findall(pattern, items_source, re.DOTALL)
            if resolutions:
                logger.info('会议纪要下载/预览使用结构化决议匹配，命中 %s 项', len(resolutions))
                break

        if resolutions:
            for _, title, decision_content, executor, target in resolutions:
                combined_item = f"{title.strip()}。{decision_content.strip().rstrip('。')}。{target.strip().rstrip('。')}"
                row_cells = tasks_table.add_row().cells
                row_cells[0].text = str(len(tasks_table.rows) - 1)
                row_cells[1].text = combined_item
                row_cells[2].text = executor.strip()
                row_cells[3].text = ''
                row_cells[4].text = ''
        else:
            for index, item in enumerate(items_source.split('\n'), 1):
                if item.strip():
                    row_cells = tasks_table.add_row().cells
                    row_cells[0].text = str(index)
                    row_cells[1].text = item.strip()
                    row_cells[2].text = ''
                    row_cells[3].text = ''
                    row_cells[4].text = ''
    else:
        row_cells = tasks_table.add_row().cells
        row_cells[0].text = '1'
        row_cells[1].text = ''
        row_cells[2].text = ''
        row_cells[3].text = ''
        row_cells[4].text = ''

    tasks_table.columns[0].width = Inches(0.5)
    tasks_table.columns[1].width = Inches(2.5)
    tasks_table.columns[2].width = Inches(1.0)
    tasks_table.columns[3].width = Inches(1.25)
    tasks_table.columns[4].width = Inches(1.25)
    return doc


def _save_minutes_preview_document(minutes):
    relative_path, absolute_path = _resolve_minutes_preview_path(minutes)
    os.makedirs(os.path.dirname(absolute_path), exist_ok=True)
    _build_minutes_document(minutes).save(absolute_path)
    return relative_path, absolute_path


@login_required
def generate_minutes_word(request, pk):
    """
    生成会议纪要Word文档并下载
    根据固定格式要求，包含公司标志、会议信息表格和会议事项表格
    """
    minutes = get_object_or_404(MeetingMinutes, pk=pk)

    if not _user_can_access_minutes(request.user, minutes):
        return HttpResponse('没有权限访问此会议纪要')

    doc = _build_minutes_document(minutes)
    response = HttpResponse(
        content_type='application/vnd.openxmlformats-officedocument.wordprocessingml.document')
    response['Content-Disposition'] = f'attachment; filename="{minutes.title}_会议纪要.docx"'
    doc.save(response)
    return response


@login_required
def generate_minutes_preview(request, pk):
    """
    使用 ONLYOFFICE 预览会议纪要 Word 文档。
    """
    minutes = get_object_or_404(MeetingMinutes, pk=pk)

    if not _user_can_access_minutes(request.user, minutes):
        return HttpResponse('没有权限预览此会议纪要')

    _save_minutes_preview_document(minutes)
    response = render(request, 'disk/onlyoffice_editor.html', {
        'editor_title': f'{minutes.title}_会议纪要.docx',
        'onlyoffice_enabled': onlyoffice_service.is_enabled(),
        'onlyoffice_config_url': reverse('personal:minutes_preview_config', args=[minutes.id]),
        'onlyoffice_editor_id': f'personal-minutes-editor-{minutes.id}',
        'onlyoffice_api_script_url': onlyoffice_service.get_editor_api_script_url(request),
    })
    response['X-Frame-Options'] = 'SAMEORIGIN'
    return response


@login_required
def minutes_preview_config(request, pk):
    minutes = get_object_or_404(MeetingMinutes, pk=pk)
    if not _user_can_access_minutes(request.user, minutes):
        return JsonResponse({'detail': 'forbidden'}, status=403)
    if not onlyoffice_service.is_enabled():
        return JsonResponse({'detail': 'ONLYOFFICE is disabled'}, status=503)

    relative_path, absolute_path = _save_minutes_preview_document(minutes)
    document_token = signing.dumps(
        {
            'minutes_id': minutes.id,
            'path': relative_path,
            'action': 'document',
            'updated_at': minutes.updated_at.isoformat() if minutes.updated_at else '',
        },
        salt=PERSONAL_MINUTES_ONLYOFFICE_DOCUMENT_SALT,
    )
    payload = onlyoffice_service.build_editor_config_from_urls(
        title=f'{minutes.title}_会议纪要.docx',
        file_ext=os.path.splitext(absolute_path)[1].lower(),
        document_url=request.build_absolute_uri(
            reverse('personal:minutes_preview_document', args=[minutes.id]))
        + f'?token={document_token}',
        document_key=onlyoffice_service.build_document_key_from_values(
            minutes.id,
            minutes.updated_at.isoformat() if minutes.updated_at else '',
            relative_path,
        ),
        user=request.user,
        can_edit=False,
        allow_download=True,
        allow_copy=True,
    )
    return JsonResponse(payload, json_dumps_params={'ensure_ascii': False})


def minutes_preview_document(request, pk):
    token = request.GET.get('token', '').strip()
    if not token:
        return JsonResponse({'code': 1, 'msg': '缺少访问令牌'}, status=403)

    try:
        payload = onlyoffice_service.load_signed_payload(
            token, PERSONAL_MINUTES_ONLYOFFICE_DOCUMENT_SALT)
    except signing.SignatureExpired:
        return JsonResponse({'code': 1, 'msg': '访问令牌已过期'}, status=403)
    except signing.BadSignature:
        return JsonResponse({'code': 1, 'msg': '访问令牌无效'}, status=403)

    minutes = get_object_or_404(MeetingMinutes, pk=pk)
    if (
        payload.get('action') != 'document' or
        int(payload.get('minutes_id', 0)) != minutes.id or
        payload.get('updated_at') != (minutes.updated_at.isoformat() if minutes.updated_at else '')
    ):
        return JsonResponse({'code': 1, 'msg': '访问令牌无效'}, status=403)

    _, absolute_path = _save_minutes_preview_document(minutes)
    response = FileResponse(
        open(absolute_path, 'rb'),
        as_attachment=False,
        filename=f'{minutes.title}_会议纪要.docx',
    )
    response['Content-Type'] = (
        'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
    )
    response['X-Frame-Options'] = 'SAMEORIGIN'
    return response


@login_required
def minutes_detail(request, pk):
    """会议纪要详情"""
    minute = get_object_or_404(MeetingMinutes, pk=pk)
    # 检查权限：非公开的会议纪要只有创建者可以查看
    if not minute.is_public and minute.user != request.user:
        messages.error(request, '您没有权限查看此会议纪要！')
        return redirect('personal:minutes_list')

    context = {'minute': minute}
    return render(request, 'personal/minutes/detail.html', context)
