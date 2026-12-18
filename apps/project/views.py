from apps.common.views_utils import generic_list_view, generic_form_view
from django import forms
from .forms import ProjectStageForm, ProjectCategoryForm, WorkTypeForm
from .models import ProjectStage, ProjectCategory, WorkType
import json
import logging
import mimetypes
import os
from django.db.models import Q
from django.db import transaction
from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.shortcuts import render, get_object_or_404
from django.views import View
from django.http import FileResponse, Http404, JsonResponse
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core import signing
from django.db.models import Count
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_exempt
from django.urls import reverse
from .models import Project, Task, ProjectDocument
from .comment_mentions import get_project_comment_candidate_users
from apps.disk.services import onlyoffice as onlyoffice_service
from django.contrib.auth import get_user_model
from apps.user.models import Admin
from apps.common.business_context import BusinessContextError, get_business_context
from datetime import datetime

User = get_user_model()
logger = logging.getLogger(__name__)

PROJECT_ONLYOFFICE_DOCUMENT_SALT = 'project.onlyoffice.document'
PROJECT_ONLYOFFICE_CALLBACK_SALT = 'project.onlyoffice.callback'
PROJECT_UPLOADED_FILES_SESSION_KEY = 'project_uploaded_documents'
DEFAULT_PAGE_SIZE = 20
MAX_PAGE_SIZE = 100


def _resolve_project_business_links(user, customer_id, contract_id):
    """验证项目客户及客户合同归属，并返回规范化的关联 ID。"""
    customer_context = get_business_context(user, 'customer', customer_id)
    normalized_contract_id = None
    if contract_id:
        contract_context = get_business_context(user, 'customer_contract', contract_id)
        if contract_context['customer']['id'] != customer_context['customer']['id']:
            raise BusinessContextError('所选合同不属于所选客户')
        normalized_contract_id = contract_context['contract']['id']
    return customer_context['customer']['id'], normalized_contract_id


def get_pagination_params(request, default_limit=DEFAULT_PAGE_SIZE):
    """Return bounded positive pagination values for table data requests."""
    def parse_positive_int(value, default, maximum=None):
        try:
            value = int(value)
        except (TypeError, ValueError):
            return default
        if value < 1:
            return default
        return min(value, maximum) if maximum else value

    return (
        parse_positive_int(request.GET.get('page'), 1),
        parse_positive_int(request.GET.get('limit'), default_limit, MAX_PAGE_SIZE),
    )


def _project_user_can_access_document(user, document):
    if user.is_superuser:
        return True
    return (
        document.creator == user or
        document.project.creator == user or
        document.project.manager == user or
        user in document.project.members.all()
    )


def _normalize_project_relative_path(relative_path):
    return str(relative_path or '').strip().replace('\\', '/').lstrip('/')


def _resolve_project_file_path(relative_path):
    normalized_path = _normalize_project_relative_path(relative_path)
    if not normalized_path:
        raise Http404('文件不存在')

    absolute_path = os.path.realpath(os.path.join(settings.MEDIA_ROOT, normalized_path))
    media_root = os.path.realpath(settings.MEDIA_ROOT)
    try:
        within_media_root = os.path.commonpath(
            [absolute_path, media_root]
        ) == media_root
    except ValueError:
        within_media_root = False
    if not within_media_root:
        raise Http404('文件不存在')
    if not os.path.exists(absolute_path):
        raise Http404('文件不存在')
    return normalized_path, absolute_path


def _get_project_file_extension(relative_path):
    return os.path.splitext(_normalize_project_relative_path(relative_path))[1].lower()


def _get_project_download_url(request, relative_path):
    normalized_path = _normalize_project_relative_path(relative_path)
    return request.build_absolute_uri(settings.MEDIA_URL + normalized_path)


def _append_uploaded_project_file(request, relative_path):
    normalized_path = _normalize_project_relative_path(relative_path)
    uploaded_paths = list(request.session.get(PROJECT_UPLOADED_FILES_SESSION_KEY, []))
    uploaded_paths = [path for path in uploaded_paths if path != normalized_path]
    uploaded_paths.append(normalized_path)
    request.session[PROJECT_UPLOADED_FILES_SESSION_KEY] = uploaded_paths[-20:]
    request.session.modified = True


def _project_uploaded_file_allowed(request, relative_path):
    normalized_path = _normalize_project_relative_path(relative_path)
    return normalized_path in set(request.session.get(PROJECT_UPLOADED_FILES_SESSION_KEY, []))


def _is_checked_post_flag(request, field_name):
    value = str(request.POST.get(field_name, '')).strip().lower()
    return value in {'1', 'true', 'on', 'yes'}


def _get_selected_auto_create_targets(request, *targets):
    return {
        target for target in targets
        if _is_checked_post_flag(request, f'auto_create_{target}')
    }


class ProjectListView(LoginRequiredMixin, View):
    """项目列表视图"""
    login_url = '/user/login/'
    redirect_field_name = 'next'

    def get(self, request):
        # 检查是否是Ajax请求数据
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return self.get_data_list(request)
        # 普通页面请求返回HTML模板
        categories = ProjectCategory.objects.filter(is_active=True)
        return render(request, 'project/project_list.html',
                      {'categories': categories})

    def get_data_list(self, request):
        # 获取查询参数
        page, limit = get_pagination_params(request)
        status = request.GET.get('status', '')
        category_id = request.GET.get('category_id', '')
        keywords = request.GET.get('keywords', '')
        manager_id = request.GET.get('manager_id', '')
        customer_id = request.GET.get('customer_id', '')

        # 构建查询条件
        queryset = Project.objects.filter(delete_time__isnull=True)

        # 状态筛选
        if status:
            queryset = queryset.filter(status=status)

        # 分类筛选
        if category_id:
            queryset = queryset.filter(category_id=category_id)

        # 项目经理筛选
        if manager_id:
            queryset = queryset.filter(manager_id=manager_id)

        # 客户筛选
        if customer_id:
            queryset = queryset.filter(customer_id=customer_id)

        # 关键词搜索
        if keywords:
            queryset = queryset.filter(
                Q(name__icontains=keywords) |
                Q(code__icontains=keywords) |
                Q(description__icontains=keywords)
            )

        # 权限过滤 - 只显示用户有权限查看的项目
        if not request.user.is_superuser:
            # 构建权限查询条件
            permission_q = Q(
                creator=request.user) | Q(
                manager=request.user) | Q(
                members=request.user)

            # 添加部门权限检查
            if hasattr(request.user, 'did') and request.user.did:
                permission_q |= Q(department_id=request.user.did)

            queryset = queryset.filter(permission_q).distinct()

        queryset = queryset.annotate(
            task_total=Count('tasks', distinct=True),
            task_completed=Count(
                'tasks', filter=Q(tasks__status=3), distinct=True),
            task_in_progress=Count(
                'tasks', filter=Q(tasks__status=2), distinct=True),
        )

        # 分页
        total = queryset.count()
        start = (page - 1) * limit
        end = start + limit
        projects = queryset.select_related(
            'category',
            'manager',
            'creator',
            'department',
            'contract',
            'customer')[
            start:end]

        # 构建返回数据
        data_list = []
        for project in projects:
            # 开始日期和结束日期优先使用合同中的日期
            start_date = project.contract.sign_date if project.contract else project.start_date
            end_date = project.contract.end_date if project.contract else project.end_date

            # 项目经理和创建人
            manager_name = project.manager.username if project.manager else ''
            creator_name = project.creator.username if project.creator else ''

            data_list.append({
                'id': project.id,
                'name': project.name,
                'code': project.code,
                'status': project.status,
                'status_display': project.status_display,
                'priority': project.priority,
                'priority_display': project.priority_display,
                'progress': project.progress,
                'category_name': project.category.name if project.category else '',
                'manager_name': manager_name,
                'creator_name': creator_name,
                'department_name': project.department.name if project.department else '',
                'customer_name': project.customer.name if project.customer else '',
                'start_date': start_date.strftime('%Y-%m-%d') if start_date else '',
                'end_date': end_date.strftime('%Y-%m-%d') if end_date else '',
                'budget': str(project.budget),
                'actual_cost': str(project.actual_cost),
                'is_overdue': project.is_overdue,
                'days_remaining': project.days_remaining,
                'task_total': project.task_total,
                'task_completed': project.task_completed,
                'task_in_progress': project.task_in_progress,
                'create_time': project.create_time.strftime('%Y-%m-%d %H:%M') if project.create_time else ''
            })

        return JsonResponse({
            'code': 0,
            'msg': 'success',
            'count': total,
            'data': data_list
        }, json_dumps_params={'ensure_ascii': False})


class ProjectDetailView(LoginRequiredMixin, View):
    """项目详情视图"""
    login_url = '/user/login/'
    redirect_field_name = 'next'

    def get(self, request, project_id):
        project = get_object_or_404(
            Project, id=project_id, delete_time__isnull=True)

        # 检查权限
        if not self.has_permission(request.user, project):
            return JsonResponse({'code': 1, 'msg': '没有权限查看此项目'}, json_dumps_params={
                                'ensure_ascii': False})

        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            # Ajax请求返回JSON数据
            return JsonResponse({
                'code': 0,
                'msg': 'success',
                'data': {
                    'id': project.id,
                    'name': project.name,
                    'code': project.code,
                    'description': project.description,
                    'status': project.status,
                    'status_display': project.status_display,
                    'priority': project.priority,
                    'priority_display': project.priority_display,
                    'progress': project.progress,
                    'category_name': project.category.name if project.category else '',
                    'manager_name': project.manager.username if project.manager else '',
                    'creator_name': project.creator.username if project.creator else '',
                    'department_name': project.department.name if project.department else '',
                    'start_date': project.start_date.strftime('%Y-%m-%d') if project.start_date else '',
                    'end_date': project.end_date.strftime('%Y-%m-%d') if project.end_date else '',
                    'budget': str(project.budget),
                    'actual_cost': str(project.actual_cost),
                    'is_overdue': project.is_overdue,
                    'days_remaining': project.days_remaining,
                    'create_time': project.create_time.strftime('%Y-%m-%d %H:%M') if project.create_time else ''
                }
            })

        # 获取项目相关数据
        from apps.project.models import Task, ProjectDocument, WorkHour
        from django.db.models import Sum, Count

        # 获取项目任务
        tasks = Task.objects.filter(
            project=project,
            delete_time__isnull=True).select_related(
            'assignee',
            'creator')

        # 获取项目文档
        documents = ProjectDocument.objects.filter(
            project=project, delete_time__isnull=True).select_related('creator')

        # 获取工时统计
        work_hours = WorkHour.objects.filter(
            task__project=project).select_related(
            'user', 'task')
        total_hours = work_hours.aggregate(total=Sum('hours'))['total'] or 0

        # 获取项目成员工时统计
        member_hours = work_hours.values('user__username').annotate(
            total_hours=Sum('hours'),
            task_count=Count('task', distinct=True)
        ).order_by('-total_hours')

        # 任务状态统计
        from django.db import models
        from datetime import date
        today = date.today()
        task_stats = tasks.aggregate(
            total_tasks=Count('id'),
            completed_tasks=Count('id', filter=models.Q(status=3)),
            in_progress_tasks=Count('id', filter=models.Q(status=2)),
            pending_tasks=Count('id', filter=models.Q(status=1)),
            overdue_tasks=Count(
                'id', filter=models.Q(
                    status__in=[
                        1, 2], end_date__lt=today)),
            low_priority_tasks=Count('id', filter=models.Q(priority=1)),
            medium_priority_tasks=Count('id', filter=models.Q(priority=2)),
            high_priority_tasks=Count('id', filter=models.Q(priority=3)),
            urgent_priority_tasks=Count('id', filter=models.Q(priority=4))
        )

        # 计算项目进度
        if task_stats['total_tasks'] > 0:
            project_progress = round(
                (task_stats['completed_tasks'] / task_stats['total_tasks']) * 100)
        else:
            project_progress = 0

        # 获取所有参与项目的成员（项目经理 + 项目成员 + 任务成员）
        all_members = list(get_project_comment_candidate_users(project))

        # 计算任务完成趋势（最近6个月）
        import datetime
        task_trend_data = {'months': [], 'created': [], 'completed': []}
        for i in range(5, -1, -1):
            target_date = today - datetime.timedelta(days=30 * i)
            month_start = target_date.replace(day=1)
            if i == 0:
                month_end = today
            else:
                next_month = month_start.replace(
                    day=28) + datetime.timedelta(days=4)
                month_end = next_month.replace(
                    day=1) - datetime.timedelta(days=1)

            month_start.strftime('%Y-%m')
            task_trend_data['months'].append(f"{target_date.month}月")

            # 统计该月新增任务数
            created_count = tasks.filter(
                create_time__gte=month_start,
                create_time__lte=month_end).count()
            task_trend_data['created'].append(created_count)

            # 统计该月完成任务数
            completed_count = tasks.filter(
                status=3,
                update_time__gte=month_start,
                update_time__lte=month_end).count()
            task_trend_data['completed'].append(completed_count)

        # 计算团队成员工作量
        member_workload = []
        for member in all_members:
            if member:
                member_tasks = tasks.filter(
                    models.Q(assignee=member) | models.Q(participants=member)
                ).distinct().count()
                member_workload.append({
                    'name': member.username if hasattr(member, 'username') else str(member),
                    'task_count': member_tasks
                })
        # 按任务数降序排序
        member_workload.sort(key=lambda x: x['task_count'], reverse=True)

        # 序列化数据为JSON字符串，供前端使用
        import json
        task_trend_data_json = json.dumps(task_trend_data)
        member_workload_json = json.dumps(member_workload)

        # 获取关联客户、合同、订单和供应商信息
        related_customers = []
        related_contracts = []
        related_orders = []
        related_suppliers = []
        related_purchases = []
        purchase_summary = {
            'count': 0,
            'total_amount': 0,
        }

        # 获取关联客户
        if project.customer_id and project.customer_id > 0:
            try:
                from apps.customer.models import Customer
                customer = Customer.objects.filter(
                    id=project.customer_id, delete_time=0).first()
                if customer:
                    related_customers.append({
                        'id': customer.id,
                        'name': customer.name
                    })
            except Exception:
                pass

        # 获取关联合同
        if project.contract:
            related_contracts.append({
                'id': project.contract.id,
                'name': project.contract.name,
                'contract_number': project.contract.contract_number,
                'amount': project.contract.amount,
                'status': project.contract.status,
                'sign_date': project.contract.sign_date.strftime('%Y-%m-%d') if project.contract.sign_date else ''
            })

        # 获取关联订单
        try:
            from apps.customer.models import CustomerOrder
            orders = CustomerOrder.objects.filter(
                contract_id=project.contract.id if project.contract else 0,
                delete_time=0
            )[:10]  # 限制显示前10个订单
            for order in orders:
                related_orders.append({
                    'id': order.id,
                    'order_number': order.order_number,
                    'amount': order.amount,
                    'status': order.status,
                    'create_time': order.create_time.strftime('%Y-%m-%d') if order.create_time else ''
                })
        except Exception:
            pass

        # 获取关联供应商（通过订单关联）
        try:
            from apps.customer.models import CustomerOrder
            from apps.contract.models import Supplier
            # 获取所有相关订单的供应商ID
            order_supplier_ids = CustomerOrder.objects.filter(
                contract_id=project.contract.id if project.contract else 0,
                delete_time=0
            ).values_list('supplier_id', flat=True).distinct()

            # 获取供应商信息
            suppliers = Supplier.objects.filter(
                id__in=order_supplier_ids, delete_time=0)[
                :10]  # 限制显示前10个供应商
            for supplier in suppliers:
                related_suppliers.append({
                    'id': supplier.id,
                    'name': supplier.name
                })
        except Exception:
            pass

        # 获取关联采购记录和采购成本汇总
        try:
            from apps.contract.models import Purchase

            purchase_queryset = Purchase.objects.filter(
                project=project,
                delete_time__isnull=True,
            ).select_related('cate').order_by('-sign_time', '-create_time')

            purchase_aggregate = purchase_queryset.aggregate(
                count=Count('id'),
                total_amount=Sum('amount'),
            )
            purchase_summary = {
                'count': purchase_aggregate['count'] or 0,
                'total_amount': purchase_aggregate['total_amount'] or 0,
            }

            for purchase in purchase_queryset[:10]:
                related_purchases.append({
                    'id': purchase.id,
                    'name': purchase.name,
                    'code': purchase.code,
                    'category': purchase.cate.title if purchase.cate else '',
                    'amount': purchase.amount,
                    'sign_time': purchase.sign_time.strftime('%Y-%m-%d') if purchase.sign_time else '',
                    'status': purchase.check_status,
                    'status_display': {
                        0: '待审核',
                        1: '审核中',
                        2: '审核通过',
                        3: '审核不通过',
                        4: '撤销审核',
                    }.get(purchase.check_status, '未知'),
                })
        except Exception:
            pass

        # 获取项目的content_type ID
        from django.contrib.contenttypes.models import ContentType
        project_content_type = ContentType.objects.get_for_model(Project)
        project_content_type_id = project_content_type.id

        context = {
            'project': project,
            'tasks': tasks,
            'documents': documents,
            'work_hours': work_hours[:20],
            'total_hours': total_hours,
            'member_hours': member_hours,
            'task_stats': task_stats,
            'task_trend_data_json': task_trend_data_json,
            'member_workload_json': member_workload_json,
            'project_progress': project_progress,
            'related_customers': related_customers,
            'related_contracts': related_contracts,
            'related_orders': related_orders,
            'related_suppliers': related_suppliers,
            'related_purchases': related_purchases,
            'purchase_summary': purchase_summary,
            'all_members': all_members,
            'project_content_type_id': project_content_type_id
        }
        return render(request, 'project/detail.html', context)

    def has_permission(self, user, project):
        """检查用户是否有权限查看项目"""
        if user.is_superuser:
            return True

        # 检查用户部门权限
        user_has_dept_permission = False
        if project.department and hasattr(user, 'did') and user.did:
            user_has_dept_permission = project.department.id == user.did

        return (
            project.creator == user or
            project.manager == user or
            user in project.members.all() or
            user_has_dept_permission
        )


class ProjectAddView(LoginRequiredMixin, View):
    """新增项目视图"""
    login_url = '/user/login/'
    redirect_field_name = 'next'

    def get(self, request):
        categories = ProjectCategory.objects.filter(is_active=True)
        users = Admin.objects.filter(status=1)

        # 生成项目编号
        import datetime
        today = datetime.date.today()
        prefix = f"PRJ{today.strftime('%Y%m%d')}"

        # 查找今天已有的项目编号
        existing_codes = Project.objects.filter(
            code__startswith=prefix,
            delete_time__isnull=True
        ).values_list('code', flat=True)

        # 生成新的编号
        counter = 1
        while True:
            new_code = f"{prefix}{counter:03d}"
            if new_code not in existing_codes:
                break
            counter += 1

        # 获取客户ID参数
        customer_id = request.GET.get('customer_id')
        customer = None
        contracts = []
        if customer_id:
            try:
                from apps.customer.models import Customer, CustomerContract
                customer_context = get_business_context(request.user, 'customer', customer_id)
                customer = Customer.objects.get(id=customer_context['customer']['id'])
                contracts = CustomerContract.objects.filter(
                    customer=customer,
                    delete_time=0,
                ).order_by('-sign_date', '-id')
            except (Customer.DoesNotExist, BusinessContextError):
                pass

        return render(request, 'project/project_form.html', {
            'categories': categories,
            'users': users,
            'is_edit': False,
            'generated_code': new_code,
            'customer': customer,
            'contracts': contracts,
        })

    @transaction.atomic
    def post(self, request):
        try:
            # 获取表单数据
            name = request.POST.get('name')
            code = request.POST.get('code')
            description = request.POST.get('description', '')
            category_id = request.POST.get('category_id')
            manager_id = request.POST.get('manager_id')
            start_date = request.POST.get('start_date')
            end_date = request.POST.get('end_date')
            budget = request.POST.get('budget', 0)
            priority = request.POST.get('priority', 2)

            # 验证必填字段
            if not all([name, code, start_date, end_date]):
                return JsonResponse({'code': 1, 'msg': '请填写所有必填字段'}, json_dumps_params={
                                    'ensure_ascii': False})

            # 验证客户关联（项目必须关联客户）
            customer_id = request.POST.get('customer_id')
            if not customer_id or customer_id == '0':
                return JsonResponse({'code': 1, 'msg': '项目必须关联客户'}, json_dumps_params={
                                    'ensure_ascii': False})

            try:
                customer_id, contract_id = _resolve_project_business_links(
                    request.user,
                    customer_id,
                    request.POST.get('contract_id'),
                )
            except BusinessContextError as exc:
                return JsonResponse({'code': 1, 'msg': str(exc)}, json_dumps_params={
                                    'ensure_ascii': False})

            # 检查项目编号是否重复
            if Project.objects.filter(code=code).exists():
                return JsonResponse({'code': 1, 'msg': '项目编号已存在'}, json_dumps_params={
                                    'ensure_ascii': False})

            # 获取用户部门
            from apps.department.models import Department
            user_department = None
            if hasattr(request.user, 'did') and request.user.did:
                try:
                    user_department = Department.objects.get(
                        id=request.user.did)
                except Department.DoesNotExist:
                    pass

            # 创建项目
            # 如果未选择项目经理，默认设置为当前用户
            if not manager_id:
                manager_id = request.user.id

            project = Project.objects.create(
                name=name,
                code=code,
                description=description,
                category_id=category_id if category_id else None,
                manager_id=manager_id,
                start_date=start_date,
                end_date=end_date,
                budget=budget,
                priority=priority,
                creator=request.user,
                department=user_department,
                customer_id=customer_id,
                contract_id=contract_id,
            )

            # 添加项目成员；选择器使用逗号分隔的 participant_ids，兼容旧复选框参数。
            participant_ids = request.POST.get('participant_ids')
            member_ids = participant_ids.split(',') if participant_ids is not None else request.POST.getlist('member_ids')
            member_ids = [member_id.strip() for member_id in member_ids if member_id.strip()]
            project.members.set(member_ids)

            # 创建项目主任务
            main_task = Task.objects.create(
                title=f"{project.name} - 主任务",
                description=f"项目 {project.name} 的主要任务",
                project=project,
                assignee=project.manager,
                start_date=project.start_date,
                end_date=project.end_date,
                priority=project.priority,
                creator=request.user,
                status=1  # 未开始
            )

            # 如果有项目成员，将他们添加为主任务的参与者
            main_task.participants.set(member_ids)

            selected_targets = _get_selected_auto_create_targets(
                request,
                'contract',
                'order',
            )
            if selected_targets:
                try:
                    contract_record = self._auto_generate_related_records(
                        project,
                        request.user,
                        selected_targets,
                    )
                    if contract_record:
                        project.contract = contract_record
                        project.save()
                except Exception as auto_gen_error:
                    import logging
                    logger = logging.getLogger(__name__)
                    logger.error(f"自动生成相关记录失败: {str(auto_gen_error)}")

            return JsonResponse({'code': 0, 'msg': '项目创建成功', 'data': {
                                'id': project.id, 'main_task_id': main_task.id}}, json_dumps_params={'ensure_ascii': False})
        except Exception as e:
            transaction.set_rollback(True)
            return JsonResponse({'code': 1, 'msg': f'创建失败: {str(e)}'}, json_dumps_params={
                                'ensure_ascii': False})

    def _auto_generate_related_records(self, project, user, selected_targets):
        """
        根据用户勾选结果生成与项目相关的记录：合同、订单
        返回创建的合同记录
        """
        import time
        import logging
        logger = logging.getLogger(__name__)

        contract_record = None

        if 'contract' in selected_targets:
            if hasattr(self, '_generate_contract_record'):
                self._generate_contract_record(project, user)
            else:
                try:
                    from apps.customer.models import CustomerContract
                    contract_record = CustomerContract.objects.create(
                        customer_id=project.customer_id,
                        name=f"{project.name}合同",
                        contract_number=f"CONT-PROJ-{project.code}-{int(time.time())}",
                        amount=project.budget,
                        sign_date=project.start_date if project.start_date else None,
                        end_date=project.end_date if project.end_date else None,
                        status='pending',
                        create_user_id=user.id,
                        auto_generated=True,
                    )
                except Exception as e:
                    logger.error(f"创建合同记录失败: {e}")

        if 'order' in selected_targets:
            if hasattr(self, '_generate_order_record'):
                self._generate_order_record(project, user)
            else:
                try:
                    from apps.customer.models import CustomerOrder
                    from apps.finance.services import FinanceLinkageService

                    order = CustomerOrder.objects.create(
                        customer_id=project.customer_id,
                        order_number=f"PO-{project.code}-{int(time.time())}",
                        product_name=project.name,
                        amount=project.budget,
                        order_date=datetime.now().date(),
                        status='pending',
                        description=f"项目订单：{project.name}",
                        create_user_id=user.id,
                        auto_generated=True,
                    )
                    FinanceLinkageService.ensure_customer_order_account(order)
                except Exception as e:
                    logger.error(f"创建客户订单记录失败: {e}")

        return contract_record


class ProjectDocumentListView(LoginRequiredMixin, View):
    """项目文档列表视图"""
    login_url = '/user/login/'
    redirect_field_name = 'next'

    def get(self, request):
        # 检查是否是Ajax请求数据
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return self.get_data_list(request)
        # 普通页面请求返回HTML模板
        projects = Project.objects.filter(delete_time__isnull=True)
        return render(request, 'project/document.html', {'projects': projects})

    def get_data_list(self, request):
        # 获取查询参数
        page, limit = get_pagination_params(request)
        project_id = request.GET.get('project_id', '')
        keywords = request.GET.get('keywords', '')

        # 构建查询条件
        queryset = ProjectDocument.objects.filter(delete_time__isnull=True)

        # 项目筛选
        if project_id:
            queryset = queryset.filter(project_id=project_id)

        # 关键词搜索
        if keywords:
            queryset = queryset.filter(
                Q(title__icontains=keywords) |
                Q(content__icontains=keywords)
            )

        # 权限过滤 - 只显示用户有权限查看的文档
        if not request.user.is_superuser:
            # 构建权限查询条件
            permission_q = (
                Q(creator=request.user) |
                Q(project__creator=request.user) |
                Q(project__manager=request.user) |
                Q(project__members=request.user)
            )

            # 添加部门权限检查
            if hasattr(request.user, 'did') and request.user.did:
                permission_q |= Q(project__department_id=request.user.did)

            queryset = queryset.filter(permission_q).distinct()

        # 分页
        total = queryset.count()
        start = (page - 1) * limit
        end = start + limit
        documents = queryset.select_related('project', 'creator')[start:end]

        # 构建返回数据
        data_list = []
        for doc in documents:
            data_list.append({
                'id': doc.id,
                'title': doc.title,
                'project_name': doc.project.name,
                'creator_name': doc.creator.username if doc.creator else '',
                'file_path': doc.file_path,
                'create_time': doc.create_time.strftime('%Y-%m-%d %H:%M')
            })

        return JsonResponse({
            'code': 0,
            'msg': 'success',
            'count': total,
            'data': data_list
        })


class ProjectEditView(LoginRequiredMixin, View):
    """编辑项目视图"""
    login_url = '/user/login/'

    def get(self, request, project_id):
        project = get_object_or_404(
            Project, id=project_id, delete_time__isnull=True)

        # 检查权限
        if not self.has_permission(request.user, project):
            return JsonResponse({'code': 1, 'msg': '没有权限编辑此项目'}, json_dumps_params={
                                'ensure_ascii': False})

        categories = ProjectCategory.objects.filter(is_active=True)
        users = Admin.objects.filter(status=1)

        # 获取项目关联的客户和可选合同信息
        customer = None
        contracts = []
        if project.customer_id and project.customer_id > 0:
            try:
                from apps.customer.models import Customer, CustomerContract
                customer = Customer.objects.filter(
                    id=project.customer_id, delete_time=0).first()
                if customer:
                    contracts = CustomerContract.objects.filter(
                        customer=customer,
                        delete_time=0,
                    ).order_by('-sign_date', '-id')
            except Exception:
                pass

        return render(request, 'project/project_form.html', {
            'project': project,
            'categories': categories,
            'users': users,
            'is_edit': True,
            'customer': customer,
            'contracts': contracts,
        })

    @transaction.atomic
    def post(self, request, project_id):
        project = get_object_or_404(
            Project, id=project_id, delete_time__isnull=True)

        # 检查权限
        if not self.has_permission(request.user, project):
            return JsonResponse({'code': 1, 'msg': '没有权限编辑此项目'}, json_dumps_params={
                                'ensure_ascii': False})

        try:
            # 获取表单数据
            name = request.POST.get('name', project.name)
            code = request.POST.get('code', project.code)
            description = request.POST.get('description', project.description)
            category_id = request.POST.get('category_id', project.category_id)
            manager_id = request.POST.get('manager_id', project.manager_id)
            customer_id = request.POST.get('customer_id', project.customer_id)
            contract_id = request.POST.get('contract_id', project.contract_id)
            start_date = request.POST.get('start_date', project.start_date)
            end_date = request.POST.get('end_date', project.end_date)
            budget = request.POST.get('budget', project.budget)
            priority = request.POST.get('priority', project.priority)
            status = request.POST.get('status', project.status)
            progress = request.POST.get('progress', project.progress)
            actual_cost = request.POST.get('actual_cost', project.actual_cost)

            # 验证必填字段
            if not all([name, code, start_date, end_date]):
                return JsonResponse({'code': 1, 'msg': '请填写所有必填字段'}, json_dumps_params={
                                    'ensure_ascii': False})

            if not customer_id or customer_id == '0':
                return JsonResponse({'code': 1, 'msg': '项目必须关联客户'}, json_dumps_params={
                                    'ensure_ascii': False})
            try:
                customer_id, normalized_contract_id = _resolve_project_business_links(
                    request.user,
                    customer_id,
                    contract_id,
                )
            except BusinessContextError as exc:
                return JsonResponse({'code': 1, 'msg': str(exc)}, json_dumps_params={
                                    'ensure_ascii': False})

            # 检查项目编号是否重复（排除当前项目）
            if Project.objects.filter(code=code).exclude(
                    id=project_id).exists():
                return JsonResponse({'code': 1, 'msg': '项目编号已存在'}, json_dumps_params={
                                    'ensure_ascii': False})

            # 更新项目
            project.name = name
            project.code = code
            project.description = description
            project.category_id = category_id if category_id else None
            project.manager_id = manager_id if manager_id else None
            project.customer_id = customer_id
            project.contract_id = normalized_contract_id
            project.start_date = start_date
            project.end_date = end_date
            project.budget = budget
            project.priority = priority
            project.status = status
            project.progress = progress
            project.actual_cost = actual_cost
            project.save()

            # 更新项目成员（处理新的员工选择器传递的participant_ids）
            member_ids = []
            participant_ids = request.POST.get('participant_ids')
            if participant_ids:
                member_ids = participant_ids.split(',')
            else:
                # 兼容旧的checkbox方式
                member_ids = request.POST.getlist('member_ids')

            if 'participant_ids' in request.POST or 'member_ids' in request.POST:
                project.members.set(member_ids)

            return JsonResponse({'code': 0, 'msg': '项目更新成功'},
                                json_dumps_params={'ensure_ascii': False})

        except Exception as e:
            transaction.set_rollback(True)
            return JsonResponse({'code': 1, 'msg': f'更新失败: {str(e)}'}, json_dumps_params={
                                'ensure_ascii': False})

    def has_permission(self, user, project):
        """检查用户是否有权限编辑项目"""
        if user.is_superuser:
            return True
        return (
            project.creator == user or
            project.manager == user
        )


class ProjectDeleteView(LoginRequiredMixin, View):
    """删除项目视图"""
    login_url = '/user/login/'

    def post(self, request, project_id):
        project = get_object_or_404(
            Project, id=project_id, delete_time__isnull=True)

        # 检查权限
        if not self.has_permission(request.user, project):
            return JsonResponse({'code': 1, 'msg': '没有权限删除此项目'}, json_dumps_params={
                                'ensure_ascii': False})

        try:
            # 软删除
            project.delete_time = timezone.now()
            project.save()

            return JsonResponse({'code': 0, 'msg': '项目删除成功'},
                                json_dumps_params={'ensure_ascii': False})

        except Exception as e:
            return JsonResponse({'code': 1, 'msg': f'删除失败: {str(e)}'}, json_dumps_params={
                                'ensure_ascii': False})

    def has_permission(self, user, project):
        """检查用户是否有权限删除项目"""
        if user.is_superuser:
            return True
        return (
            project.creator == user or
            project.manager == user
        )


class ProjectDocumentAddView(LoginRequiredMixin, View):
    """新增项目文档视图"""
    login_url = '/user/login/'

    def get(self, request):
        projects = Project.objects.filter(delete_time__isnull=True)
        # 获取URL参数中的project_id，用于预选项目
        selected_project_id = request.GET.get('project_id', '')

        return render(request, 'project/document_form.html', {
            'projects': projects,
            'selected_project_id': selected_project_id,
            'is_edit': False
        })

    def post(self, request):
        try:
            # 获取表单数据
            title = request.POST.get('title')
            content = request.POST.get('content', '')
            project_id = request.POST.get('project_id')
            file_path = request.POST.get('file_path', '')

            # 验证必填字段
            if not all([title, project_id]):
                return JsonResponse({'code': 1, 'msg': '请填写标题和选择项目'}, json_dumps_params={
                                    'ensure_ascii': False})

            # 创建文档
            document = ProjectDocument.objects.create(
                title=title,
                content=content,
                project_id=project_id,
                file_path=file_path,
                creator=request.user
            )

            return JsonResponse({'code': 0, 'msg': '文档创建成功', 'data': {
                                'id': document.id}}, json_dumps_params={'ensure_ascii': False})

        except Exception as e:
            return JsonResponse({'code': 1, 'msg': f'创建失败: {str(e)}'}, json_dumps_params={
                                'ensure_ascii': False})


class ProjectCategoryListView(LoginRequiredMixin, View):
    """项目分类列表视图"""
    login_url = '/user/login/'

    def get(self, request):
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return self.get_data_list(request)
        return render(request, 'project/category_list.html')

    def get_data_list(self, request):
        try:
            page, limit = get_pagination_params(request)
            keywords = request.GET.get('keywords', '')

            queryset = ProjectCategory.objects.all()

            if keywords:
                queryset = queryset.filter(
                    Q(name__icontains=keywords) |
                    Q(description__icontains=keywords)
                )

            total = queryset.count()
            start = (page - 1) * limit
            end = start + limit
            categories = queryset[start:end]

            data_list = []
            for category in categories:
                create_time_str = ''
                if hasattr(category, 'create_time'):
                    create_time_str = category.create_time.strftime(
                        '%Y-%m-%d %H:%M')
                elif hasattr(category, 'created_at'):
                    create_time_str = category.created_at.strftime(
                        '%Y-%m-%d %H:%M')
                data_list.append({
                    'id': category.id,
                    'name': category.name,
                    'description': category.description,
                    'sort': category.sort_order,
                    'status': category.is_active,
                    'status_display': '启用' if category.is_active else '禁用',
                    'create_time': create_time_str
                })

            return JsonResponse({
                'code': 0,
                'msg': 'success',
                'count': total,
                'data': data_list
            })
        except Exception as e:
            return JsonResponse({
                'code': 1,
                'msg': f'获取数据失败: {str(e)}',
                'count': 0,
                'data': []
            })


class ProjectCategoryAddView(LoginRequiredMixin, View):
    """新增项目分类视图"""
    login_url = '/user/login/'

    def get(self, request):
        custom_form, custom_fields = self._custom_field_form(request)
        return render(request, 'project/category_form.html', {
            'custom_field_form_fields': [custom_form[f'custom_field_{field.key}'] for field in custom_fields],
        })

    @staticmethod
    def _custom_field_form(request, obj=None):
        from apps.common.custom_fields import add_custom_fields_to_form
        form = forms.Form(request.POST or None)
        fields = add_custom_fields_to_form(form, ProjectCategory, obj, request.user,
                                            action='change' if obj else 'add')
        return form, fields

    def post(self, request):
        try:
            custom_form, custom_fields = self._custom_field_form(request)
            if not custom_form.is_valid():
                return JsonResponse({'code': 1, 'msg': '扩展字段校验失败', 'errors': custom_form.errors})
            name = request.POST.get('name')
            description = request.POST.get('description', '')
            sort = request.POST.get('sort', 0)
            is_active = request.POST.get('status') == '1'

            if not name:
                return JsonResponse({'code': 1, 'msg': '分类名称不能为空'})

            if ProjectCategory.objects.filter(name=name).exists():
                return JsonResponse({'code': 1, 'msg': '分类名称已存在'})

            from django.db import transaction
            with transaction.atomic():
                category = ProjectCategory.objects.create(
                    name=name,
                    description=description,
                    sort_order=int(sort),
                    is_active=is_active
                )
                if custom_fields:
                    from apps.common.custom_fields import save_form_custom_field_values
                    save_form_custom_field_values(request.user, ProjectCategory, category,
                                                  custom_fields, custom_form.cleaned_data, action='add')

            return JsonResponse({'code': 0, 'msg': '分类创建成功'})

        except Exception as e:
            return JsonResponse({'code': 1, 'msg': f'创建失败: {str(e)}'})


class ProjectCategoryEditView(LoginRequiredMixin, View):
    """编辑项目分类视图"""
    login_url = '/user/login/'

    def get(self, request, category_id):
        try:
            category = get_object_or_404(ProjectCategory, id=category_id)
            custom_form, custom_fields = ProjectCategoryAddView._custom_field_form(request, category)
            return render(request, 'project/category_form.html',
                          {'category': category,
                           'custom_field_form_fields': [custom_form[f'custom_field_{field.key}'] for field in custom_fields]})
        except Exception as e:
            return JsonResponse({'code': 1, 'msg': f'获取分类信息失败: {str(e)}'})

    def post(self, request, category_id):
        try:
            category = get_object_or_404(ProjectCategory, id=category_id)
            custom_form, custom_fields = ProjectCategoryAddView._custom_field_form(request, category)
            if not custom_form.is_valid():
                return JsonResponse({'code': 1, 'msg': '扩展字段校验失败', 'errors': custom_form.errors})

            name = request.POST.get('name')
            description = request.POST.get('description', '')
            sort = request.POST.get('sort', 0)
            is_active = request.POST.get('status') == '1'

            if not name:
                return JsonResponse({'code': 1, 'msg': '分类名称不能为空'})

            if ProjectCategory.objects.filter(
                    name=name).exclude(id=category_id).exists():
                return JsonResponse({'code': 1, 'msg': '分类名称已存在'})

            category.name = name
            category.description = description
            category.sort_order = int(sort)
            category.is_active = is_active
            from django.db import transaction
            with transaction.atomic():
                category.save()
                if custom_fields:
                    from apps.common.custom_fields import save_form_custom_field_values
                    save_form_custom_field_values(request.user, ProjectCategory, category,
                                                  custom_fields, custom_form.cleaned_data, action='change')

            return JsonResponse({'code': 0, 'msg': '分类更新成功'})

        except Exception as e:
            return JsonResponse({'code': 1, 'msg': f'更新失败: {str(e)}'})


class ProjectCategoryDeleteView(LoginRequiredMixin, View):
    """删除项目分类视图"""
    login_url = '/user/login/'

    def post(self, request, category_id):
        try:
            category = get_object_or_404(ProjectCategory, id=category_id)

            # 检查是否有项目使用此分类
            if Project.objects.filter(category=category).exists():
                return JsonResponse({'code': 1, 'msg': '该分类下还有项目，无法删除'})

            category.delete()
            return JsonResponse({'code': 0, 'msg': '分类删除成功'})

        except Exception as e:
            return JsonResponse({'code': 1, 'msg': f'删除失败: {str(e)}'})


class ProjectDocumentEditView(LoginRequiredMixin, View):
    """编辑项目文档视图"""
    login_url = '/user/login/'

    def get(self, request, doc_id):
        try:
            document = get_object_or_404(
                ProjectDocument, id=doc_id, delete_time__isnull=True)
            projects = Project.objects.filter(delete_time__isnull=True)

            # 检查权限
            if not self.has_permission(request.user, document):
                return JsonResponse({'code': 1, 'msg': '没有权限编辑此文档'})

            file_ext = _get_project_file_extension(document.file_path)
            return render(request, 'project/document_form.html', {
                'document': document,
                'projects': projects,
                'is_edit': True,
                'document_file_url': _get_project_download_url(request, document.file_path)
                if document.file_path else '',
                'document_file_ext': file_ext,
                'document_onlyoffice_url': (
                    reverse('project:project_document_onlyoffice', args=[document.id])
                    if onlyoffice_service.is_supported_extension(file_ext)
                    else ''
                ),
            })
        except Exception as e:
            return JsonResponse({'code': 1, 'msg': f'获取文档信息失败: {str(e)}'})

    def post(self, request, doc_id):
        try:
            document = get_object_or_404(
                ProjectDocument, id=doc_id, delete_time__isnull=True)

            # 检查权限
            if not self.has_permission(request.user, document):
                return JsonResponse({'code': 1, 'msg': '没有权限编辑此文档'})

            title = request.POST.get('title')
            project_id = request.POST.get('project_id')
            content = request.POST.get('content', '')
            file_path = request.POST.get('file_path', '')

            if not title:
                return JsonResponse({'code': 1, 'msg': '文档标题不能为空'})

            if not project_id:
                return JsonResponse({'code': 1, 'msg': '请选择所属项目'})

            project = get_object_or_404(
                Project, id=project_id, delete_time__isnull=True)

            document.title = title
            document.project = project
            document.content = content
            if file_path:  # 只有上传了新文件才更新文件路径
                document.file_path = file_path
            document.save()

            return JsonResponse({'code': 0, 'msg': '文档更新成功'})

        except Exception as e:
            return JsonResponse({'code': 1, 'msg': f'更新失败: {str(e)}'})

    def has_permission(self, user, document):
        """检查用户是否有权限编辑文档"""
        return _project_user_can_access_document(user, document)


class ProjectDocumentDeleteView(LoginRequiredMixin, View):
    """删除项目文档视图"""
    login_url = '/user/login/'

    def post(self, request, doc_id):
        try:
            document = get_object_or_404(
                ProjectDocument, id=doc_id, delete_time__isnull=True)

            # 检查权限
            if not self.has_permission(request.user, document):
                return JsonResponse({'code': 1, 'msg': '没有权限删除此文档'})

            # 软删除
            from django.utils import timezone
            document.delete_time = timezone.now()
            document.save()

            return JsonResponse({'code': 0, 'msg': '文档删除成功'})

        except Exception as e:
            return JsonResponse({'code': 1, 'msg': f'删除失败: {str(e)}'})

    def has_permission(self, user, document):
        """检查用户是否有权限删除文档"""
        return _project_user_can_access_document(user, document)


class ProjectDocumentDetailView(LoginRequiredMixin, View):
    """项目文档详情视图"""
    login_url = '/user/login/'

    def get(self, request, doc_id):
        try:
            document = get_object_or_404(
                ProjectDocument, id=doc_id, delete_time__isnull=True)

            # 检查权限
            if not self.has_permission(request.user, document):
                return JsonResponse({'code': 1, 'msg': '没有权限查看此文档'})

            file_ext = _get_project_file_extension(document.file_path)
            context = {
                'document': document,
                'document_file_url': _get_project_download_url(request, document.file_path)
                if document.file_path else '',
                'document_file_ext': file_ext,
                'document_onlyoffice_url': (
                    reverse('project:project_document_onlyoffice', args=[document.id])
                    if onlyoffice_service.is_supported_extension(file_ext)
                    else ''
                ),
            }
            return render(request, 'project/document_detail.html', context)
        except Exception as e:
            return JsonResponse({'code': 1, 'msg': f'获取文档详情失败: {str(e)}'})

    def has_permission(self, user, document):
        """检查用户是否有权限查看文档"""
        return _project_user_can_access_document(user, document)


class ProjectDocumentOnlyOfficeEditorView(LoginRequiredMixin, View):
    login_url = '/user/login/'

    def get(self, request, doc_id):
        document = get_object_or_404(
            ProjectDocument, id=doc_id, delete_time__isnull=True)
        if not _project_user_can_access_document(request.user, document):
            raise Http404('文档不存在或无权访问')

        response = render(request, 'disk/onlyoffice_editor.html', {
            'editor_title': document.title,
            'onlyoffice_enabled': onlyoffice_service.is_enabled(),
            'onlyoffice_config_url': reverse(
                'project:project_document_onlyoffice_config', args=[document.id]),
            'onlyoffice_editor_id': f'project-onlyoffice-editor-{document.id}',
            'onlyoffice_api_script_url': onlyoffice_service.get_editor_api_script_url(request),
        })
        response['X-Frame-Options'] = 'SAMEORIGIN'
        return response


class ProjectDocumentOnlyOfficeConfigView(LoginRequiredMixin, View):
    login_url = '/user/login/'

    def get(self, request, doc_id):
        document = get_object_or_404(
            ProjectDocument, id=doc_id, delete_time__isnull=True)
        if not _project_user_can_access_document(request.user, document):
            return JsonResponse({'detail': 'forbidden'}, status=403)
        if not onlyoffice_service.is_enabled():
            return JsonResponse({'detail': 'ONLYOFFICE is disabled'}, status=503)

        file_ext = _get_project_file_extension(document.file_path)
        if not onlyoffice_service.is_supported_extension(file_ext):
            return JsonResponse({'detail': 'unsupported file type'}, status=400)
        _resolve_project_file_path(document.file_path)

        document_url = reverse('project:project_document_onlyoffice_file')
        document_token = signing.dumps(
            {'doc_id': document.id, 'action': 'document'},
            salt=PROJECT_ONLYOFFICE_DOCUMENT_SALT,
        )
        can_edit = request.user.has_perm('user.change_project_document')
        callback_url = None
        if can_edit:
            callback_token = signing.dumps(
                {'doc_id': document.id, 'action': 'callback', 'actor_id': request.user.pk},
                salt=PROJECT_ONLYOFFICE_CALLBACK_SALT,
            )
            callback_url = request.build_absolute_uri(reverse(
                'project:project_document_onlyoffice_callback', args=[document.id])) + f'?token={callback_token}'
        payload = onlyoffice_service.build_editor_config_from_urls(
            title=document.title or os.path.basename(document.file_path),
            file_ext=file_ext,
            document_url=request.build_absolute_uri(
                f'{document_url}?token={document_token}'),
            document_key=onlyoffice_service.build_document_key_from_values(
                document.id,
                document.update_time.isoformat() if document.update_time else '',
                document.file_path,
            ),
            user=request.user,
            can_edit=can_edit,
            allow_download=True,
            allow_copy=True,
            callback_url=callback_url,
        )
        return JsonResponse(payload, json_dumps_params={'ensure_ascii': False})


class ProjectDocumentTempOnlyOfficeEditorView(LoginRequiredMixin, View):
    login_url = '/user/login/'

    def get(self, request):
        relative_path = _normalize_project_relative_path(request.GET.get('path'))
        title = (request.GET.get('title') or os.path.basename(relative_path or '')).strip()
        if not relative_path or not _project_uploaded_file_allowed(request, relative_path):
            raise Http404('文件不存在或无权访问')
        file_ext = _get_project_file_extension(relative_path)
        if not onlyoffice_service.is_supported_extension(file_ext):
            raise Http404('文件格式不支持')
        _resolve_project_file_path(relative_path)

        config_url = reverse('project:project_document_temp_onlyoffice_config')
        config_url += f'?path={relative_path}&title={title}'
        response = render(request, 'disk/onlyoffice_editor.html', {
            'editor_title': title,
            'onlyoffice_enabled': onlyoffice_service.is_enabled(),
            'onlyoffice_config_url': config_url,
            'onlyoffice_editor_id': 'project-onlyoffice-temp-editor',
            'onlyoffice_api_script_url': onlyoffice_service.get_editor_api_script_url(request),
        })
        response['X-Frame-Options'] = 'SAMEORIGIN'
        return response


class ProjectDocumentTempOnlyOfficeConfigView(LoginRequiredMixin, View):
    login_url = '/user/login/'

    def get(self, request):
        relative_path = _normalize_project_relative_path(request.GET.get('path'))
        title = (request.GET.get('title') or os.path.basename(relative_path or '')).strip()
        if not relative_path or not _project_uploaded_file_allowed(request, relative_path):
            return JsonResponse({'detail': 'forbidden'}, status=403)
        if not onlyoffice_service.is_enabled():
            return JsonResponse({'detail': 'ONLYOFFICE is disabled'}, status=503)

        file_ext = _get_project_file_extension(relative_path)
        if not onlyoffice_service.is_supported_extension(file_ext):
            return JsonResponse({'detail': 'unsupported file type'}, status=400)
        _resolve_project_file_path(relative_path)

        document_token = signing.dumps(
            {'path': relative_path, 'title': title, 'action': 'document', 'temp': True},
            salt=PROJECT_ONLYOFFICE_DOCUMENT_SALT,
        )
        payload = onlyoffice_service.build_editor_config_from_urls(
            title=title,
            file_ext=file_ext,
            document_url=request.build_absolute_uri(
                reverse('project:project_document_onlyoffice_file')) + f'?token={document_token}',
            document_key=onlyoffice_service.build_document_key_from_values(
                'temp',
                relative_path,
                title,
            ),
            user=request.user,
            can_edit=False,
            allow_download=True,
            allow_copy=True,
        )
        return JsonResponse(payload, json_dumps_params={'ensure_ascii': False})


class ProjectDocumentOnlyOfficeFileView(View):
    def get(self, request):
        token = request.GET.get('token', '').strip()
        if not token:
            return JsonResponse({'code': 1, 'msg': '缺少访问令牌'}, status=403)

        try:
            payload = onlyoffice_service.load_signed_payload(
                token, PROJECT_ONLYOFFICE_DOCUMENT_SALT)
        except signing.SignatureExpired:
            return JsonResponse({'code': 1, 'msg': '访问令牌已过期'}, status=403)
        except signing.BadSignature:
            return JsonResponse({'code': 1, 'msg': '访问令牌无效'}, status=403)

        if payload.get('temp'):
            relative_path = payload.get('path')
            title = payload.get('title') or os.path.basename(relative_path or '')
        else:
            document = get_object_or_404(
                ProjectDocument,
                id=int(payload.get('doc_id', 0)),
                delete_time__isnull=True,
            )
            relative_path = document.file_path
            title = document.title or os.path.basename(relative_path or '')

        _, absolute_path = _resolve_project_file_path(relative_path)
        response = FileResponse(open(absolute_path, 'rb'), as_attachment=False, filename=title)
        content_type, _ = mimetypes.guess_type(absolute_path)
        if content_type:
            response['Content-Type'] = content_type
        response['X-Frame-Options'] = 'SAMEORIGIN'
        return response


@method_decorator(csrf_exempt, name='dispatch')
class ProjectDocumentOnlyOfficeCallbackView(View):
    def post(self, request, doc_id):
        token = request.GET.get('token', '').strip()
        if not token:
            return JsonResponse({'error': 1}, status=403)

        try:
            payload = onlyoffice_service.load_signed_payload(
                token, PROJECT_ONLYOFFICE_CALLBACK_SALT)
        except signing.SignatureExpired:
            return JsonResponse({'error': 1}, status=403)
        except signing.BadSignature:
            return JsonResponse({'error': 1}, status=403)

        if (
            payload.get('action') != 'callback' or
            int(payload.get('doc_id', 0)) != doc_id or
            not payload.get('actor_id')
        ):
            return JsonResponse({'error': 1}, status=403)

        try:
            body = json.loads(request.body.decode('utf-8') or '{}')
        except (TypeError, ValueError):
            return JsonResponse({'error': 1}, status=400)

        if not onlyoffice_service.validate_callback_token(request, body):
            return JsonResponse({'error': 1}, status=403)
        if not onlyoffice_service.should_persist_status(body.get('status')):
            return JsonResponse({'error': 0})

        file_url = (body.get('url') or '').strip()
        if not file_url:
            return JsonResponse({'error': 1}, status=400)

        document = get_object_or_404(
            ProjectDocument, id=doc_id, delete_time__isnull=True)
        actor = User.objects.filter(pk=payload['actor_id'], status=1).first()
        if (not actor or not actor.has_perm('user.change_project_document')
                or not _project_user_can_access_document(actor, document)):
            return JsonResponse({'error': 1}, status=403)
        _, absolute_path = _resolve_project_file_path(document.file_path)

        try:
            content = onlyoffice_service.fetch_saved_document(file_url)
            with open(absolute_path, 'wb') as handle:
                handle.write(content)
            document.save(update_fields=['update_time'])
        except ValueError:
            return JsonResponse({'error': 1}, status=400)
        except Exception:
            logger.exception('项目文档 ONLYOFFICE 回调保存失败: doc_id=%s', doc_id)
            return JsonResponse({'error': 1}, status=500)

        return JsonResponse({'error': 0})


class ProjectDocumentUploadView(LoginRequiredMixin, View):
    """项目文档文件上传视图"""
    login_url = '/user/login/'

    def get(self, request):
        from django.http import JsonResponse
        return JsonResponse({'code': 0, 'msg': 'ready'})

    def post(self, request):
        try:
            import os
            import uuid
            from django.conf import settings
            from django.core.files.storage import default_storage
            from django.core.files.base import ContentFile

            if 'file' not in request.FILES:
                return JsonResponse({'code': 1, 'msg': '没有选择文件'})

            file = request.FILES['file']

            # 检查文件大小（50MB）
            if file.size > 50 * 1024 * 1024:
                return JsonResponse({'code': 1, 'msg': '文件大小不能超过50MB'})

            # 检查文件类型
            allowed_extensions = [
                '.doc',
                '.docx',
                '.pdf',
                '.txt',
                '.xls',
                '.xlsx',
                '.ppt',
                '.pptx',
                '.zip',
                '.rar']
            file_extension = os.path.splitext(file.name)[1].lower()
            if file_extension not in allowed_extensions:
                return JsonResponse({'code': 1, 'msg': '不支持的文件格式'})

            # 生成唯一文件名
            unique_filename = f"{uuid.uuid4().hex}{file_extension}"

            # 创建上传目录
            upload_dir = 'documents'
            if not os.path.exists(os.path.join(
                    settings.MEDIA_ROOT, upload_dir)):
                os.makedirs(os.path.join(settings.MEDIA_ROOT, upload_dir))

            # 保存文件
            file_path = os.path.join(upload_dir, unique_filename)
            saved_path = default_storage.save(
                file_path, ContentFile(file.read()))
            _append_uploaded_project_file(request, saved_path)

            # 生成访问URL
            file_url = request.build_absolute_uri(
                settings.MEDIA_URL + saved_path)

            return JsonResponse({
                'code': 0,
                'msg': '文件上传成功',
                'data': {
                    'file_path': saved_path,
                    'file_url': file_url,
                    'original_name': file.name,
                    'file_size': file.size
                }
            })

        except Exception as e:
            return JsonResponse({'code': 1, 'msg': f'上传失败: {str(e)}'})


@login_required
def project_stage_list(request):
    return generic_list_view(
        request,
        ProjectStage,
        'project/project_stage_list.html',
        search_fields=['name', 'code']
    )


@login_required
def project_stage_form(request, pk=None):
    return generic_form_view(
        request,
        ProjectStage,
        ProjectStageForm,
        'project/project_stage_form.html',
        'project:project_stage_list',
        pk
    )


@login_required
def project_category_list(request):
    return generic_list_view(
        request,
        ProjectCategory,
        'project/project_category_list.html',
        search_fields=['name', 'code']
    )


@login_required
def project_category_form(request, pk=None):
    return generic_form_view(
        request,
        ProjectCategory,
        ProjectCategoryForm,
        'project/project_category_form.html',
        'basedata:project_category_list',
        pk
    )


@login_required
def work_type_list(request):
    return generic_list_view(
        request,
        WorkType,
        'project/work_type_list.html',
        search_fields=['name', 'code']
    )


@login_required
def work_type_form(request, pk=None):
    return generic_form_view(
        request,
        WorkType,
        WorkTypeForm,
        'project/work_type_form.html',
        'project:work_type_list',
        pk
    )
