"""
统一员工管理视图
整合user应用和adm应用中的员工管理功能
"""

from datetime import datetime
from django.shortcuts import render
from django.contrib.auth.mixins import PermissionRequiredMixin
from django.http import Http404, JsonResponse
from django.views import View
from django.views.generic import ListView, DetailView, CreateView, UpdateView
from django.db import transaction
from django.db.models import Q
from django.db.models.deletion import Collector, ProtectedError, RestrictedError

# 导入自定义登录验证混入类
from apps.system.views.base import CustomLoginRequiredMixin

from apps.user.models.admin import Admin
from apps.user.department_scope import (
    can_manage_employee, check_employee_management, filter_departments_by_scope,
    filter_employees_by_department, visible_department_ids,
)
from apps.department.models import Department
from apps.user.forms import EmployeeForm
from apps.user.forms.employee_forms import (
    RewardPunishmentForm, EmployeeCareForm, EmployeeContractForm, PersonalProfileForm,
)
from apps.user.utils.date_utils import (
    date_to_legacy_date, format_legacy_date, format_legacy_datetime,
)

# 导入user应用中的统一数据模型
from apps.user.models import (
    EmployeeFile, EmployeeTransfer, EmployeeDimission,
    RewardPunishment, EmployeeCare, EmployeeContract
)


def normalize_employee_entry_time(data):
    """Normalize browser date strings before any legacy integer field is bound."""
    if data is None:
        return data

    value = str(data.get('entry_time') or '').strip()
    if not value or value.isdigit():
        return data

    for date_format in ('%Y-%m-%d', '%Y/%m/%d'):
        try:
            normalized = data.copy()
            normalized['entry_time'] = str(date_to_legacy_date(datetime.strptime(value, date_format).date()))
            return normalized
        except ValueError:
            continue
    return data


class EmployeeFormDataMixin:
    """Apply legacy-date normalization on every employee create/update request."""

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['operator'] = self.request.user
        if self.request.method in ('POST', 'PUT'):
            kwargs['data'] = normalize_employee_entry_time(kwargs.get('data'))
        return kwargs


class EmployeeListView(CustomLoginRequiredMixin, PermissionRequiredMixin, ListView):
    """员工列表视图 - 整合AdminListAPIView功能"""
    model = Admin
    template_name = 'user/list.html'
    context_object_name = 'employees'
    paginate_by = 20
    permission_required = 'user.view_employee'

    def get_queryset(self):
        queryset = filter_employees_by_department(Admin.objects.all(), self.request.user)

        # 搜索功能
        keyword = self.request.GET.get('keyword', '')
        if keyword:
            queryset = queryset.filter(
                Q(username__icontains=keyword) |
                Q(name__icontains=keyword) |
                Q(job_number__icontains=keyword) |
                Q(mobile__icontains=keyword)
            )

        # 部门筛选
        department_id = self.request.GET.get('department_id')
        if department_id:
            if not department_id.isascii() or not department_id.isdecimal() or len(department_id) > 10:
                raise Http404
            department_id = int(department_id)
            visible_ids = visible_department_ids(self.request.user)
            if visible_ids is not None and department_id not in visible_ids:
                raise Http404
            queryset = queryset.filter(did=department_id)

        # 状态筛选
        status = self.request.GET.get('status')
        if status in {'-1', '0', '1', '2'}:
            queryset = queryset.filter(status=status)

        return queryset.order_by('-create_time')

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['departments'] = filter_departments_by_scope(Department.objects.all(), self.request.user)
        context['search_keyword'] = self.request.GET.get('keyword', '')
        context['selected_department'] = self.request.GET.get(
            'department_id', '')
        context['selected_status'] = self.request.GET.get('status', '')

        # 生成部门树形数据
        context['department_tree'] = self._build_department_tree()

        return context

    def _build_department_tree(self):
        """构建部门树形结构数据，符合layui.tree组件格式"""
        departments = filter_departments_by_scope(
            Department.objects.filter(status=1).order_by('sort', 'id'), self.request.user,
        )

        # 构建部门映射
        department_map = {}
        for dept in departments:
            department_map[dept.id] = {
                'id': dept.id,
                'title': dept.name,  # layui.tree直接使用title字段
                'pid': dept.pid,
                'children': []
            }

        # 构建树形结构
        tree = []
        for dept_data in department_map.values():
            if dept_data['pid'] not in department_map:
                # 根节点
                tree.append(dept_data)
            else:
                # 子节点，添加到父节点的children中
                parent_id = dept_data['pid']
                if parent_id in department_map:
                    department_map[parent_id]['children'].append(dept_data)

        return tree


class EmployeeDetailView(CustomLoginRequiredMixin, PermissionRequiredMixin, DetailView):
    """员工详情视图 - 整合AdminDetailView功能"""
    model = Admin
    template_name = 'user/detail.html'
    context_object_name = 'employee'
    permission_required = 'user.view_employee'

    def get_queryset(self):
        return filter_employees_by_department(super().get_queryset(), self.request.user).prefetch_related('secondary_departments')

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        employee = self.object
        context['can_edit_employee'] = self.request.user.has_perm('user.change_employee') and can_manage_employee(self.request.user, employee)

        context['primary_department'] = Department.objects.filter(
            id=employee.did).first() if employee.did else None
        context['manager'] = filter_employees_by_department(Admin.objects.all(), self.request.user).filter(
            id=employee.pid).first() if employee.pid else None
        context['secondary_departments'] = employee.secondary_departments.all()
        context['entry_time_display'] = format_legacy_date(employee.entry_time) or '-'
        context['last_login_time_display'] = (
            format_legacy_datetime(employee.last_login_time) or '从未登录'
        )

        # 获取员工档案信息
        try:
            context['employee_file'] = EmployeeFile.objects.get(
                employee=employee)
        except EmployeeFile.DoesNotExist:
            context['employee_file'] = None

        # 获取调动记录
        context['transfer_records'] = EmployeeTransfer.objects.filter(
            employee=employee
        ).order_by('-created_at')[:10]

        # 获取离职记录
        context['dimission_records'] = EmployeeDimission.objects.filter(
            employee=employee
        ).order_by('-created_at')[:10]

        # 获取奖惩记录
        context['reward_punishment_records'] = RewardPunishment.objects.filter(
            employee=employee
        ).order_by('-created_at')[:10] if self.request.user.has_perm('user.view_reward_punishment') else []

        # 获取关怀记录
        context['care_records'] = EmployeeCare.objects.filter(
            employee=employee
        ).order_by('-care_date')[:10] if self.request.user.has_perm('user.view_employee_care') else []

        # 获取合同信息
        context['contracts'] = EmployeeContract.objects.filter(
            employee=employee
        ).order_by('-created_at')[:10] if self.request.user.has_perm('user.view_employee_contract') else []

        return context


class EmployeeCreateView(EmployeeFormDataMixin, CustomLoginRequiredMixin, PermissionRequiredMixin, CreateView):
    """员工创建视图 - 整合AdminCreateView功能"""
    model = Admin
    form_class = EmployeeForm
    template_name = 'user/form.html'
    permission_required = 'user.add_employee'

    def form_valid(self, form):
        with transaction.atomic():
            employee = form.save()

            return JsonResponse({
                'code': 0,
                'msg': '员工创建成功',
                'data': {'id': employee.id}
            })

    def form_invalid(self, form):
        return JsonResponse({
            'code': 1,
            'msg': '表单验证失败',
            'form_errors': form.errors
        })


class EmployeeUpdateView(EmployeeFormDataMixin, CustomLoginRequiredMixin, PermissionRequiredMixin, UpdateView):
    """员工更新视图 - 整合AdminUpdateView功能"""
    model = Admin
    form_class = EmployeeForm
    template_name = 'user/form.html'
    permission_required = 'user.change_employee'

    def get_queryset(self):
        queryset = filter_employees_by_department(super().get_queryset(), self.request.user)
        return queryset.select_for_update() if self.request.method in {'POST', 'PUT'} else queryset

    def get_object(self, queryset=None):
        employee = super().get_object(queryset)
        check_employee_management(self.request.user, employee)
        return employee

    @transaction.atomic
    def dispatch(self, request, *args, **kwargs):
        return super().dispatch(request, *args, **kwargs)

    def form_valid(self, form):
        with transaction.atomic():
            employee = form.save()

            return JsonResponse({
                'code': 0,
                'msg': '员工信息更新成功',
                'data': {'id': employee.id}
            })

    def form_invalid(self, form):
        return JsonResponse({
            'code': 1,
            'msg': '表单验证失败',
            'form_errors': form.errors
        })


class EmployeeDeleteView(CustomLoginRequiredMixin, PermissionRequiredMixin, View):
    """员工删除视图 - 整合AdminDeleteView功能"""

    permission_required = 'user.delete_employee'

    def post(self, request):
        raw_ids = request.POST.getlist('ids[]')
        if not raw_ids or any(not pk.isascii() or not pk.isdecimal() or len(pk) > 18 for pk in raw_ids):
            return JsonResponse({'code': 400, 'msg': '请选择有效的员工'}, status=400)
        employee_ids = {int(pk) for pk in raw_ids}
        if request.user.pk in employee_ids:
            return JsonResponse({'code': 400, 'msg': '不能删除正在使用的账号'}, status=400)

        try:
            with transaction.atomic():
                queryset = filter_employees_by_department(Admin.objects.all(), request.user).filter(pk__in=employee_ids)
                employees = list(queryset.select_for_update())
                if len(employees) != len(employee_ids):
                    return JsonResponse({'code': 404, 'msg': '部分员工不存在'}, status=404)
                for employee in employees:
                    check_employee_management(request.user, employee)
                collector = Collector(using=queryset.db)
                collector.collect(employees)
                account_models = {Admin, Admin.groups.through, Admin.user_permissions.through,
                                  Admin.secondary_departments.through}
                if any(records for model, records in collector.data.items() if model not in account_models) or any(
                    records.exists() for records in collector.fast_deletes if records.model not in account_models
                ):
                    return JsonResponse({'code': 409, 'msg': '员工仍有关联记录，请先停用账号'}, status=409)
                _, deleted = collector.delete()
        except (ProtectedError, RestrictedError):
            return JsonResponse({'code': 409, 'msg': '员工仍有关联记录，请先停用账号'}, status=409)

        deleted_count = deleted.get(Admin._meta.label, 0)
        return JsonResponse({'code': 0, 'msg': f'成功删除 {deleted_count} 名员工',
                             'data': {'deleted_count': deleted_count}})


# 专项管理功能视图（从adm应用迁移）

def employee_records(queryset, user):
    return queryset.filter(employee_id__in=filter_employees_by_department(Admin.objects.all(), user))


class EmployeeRecordScopeMixin:
    def get_queryset(self):
        return employee_records(super().get_queryset(), self.request.user)

    def get_form(self, form_class=None):
        form = super().get_form(form_class)
        form.fields['employee'].queryset = filter_employees_by_department(form.fields['employee'].queryset, self.request.user)
        if 'department' in form.fields:
            form.fields['department'].queryset = filter_departments_by_scope(form.fields['department'].queryset, self.request.user)
        return form


class EmployeeTransferListView(CustomLoginRequiredMixin, ListView):
    """员工调动记录列表"""
    model = EmployeeTransfer
    template_name = 'user/list.html'
    paginate_by = 20

    def get_queryset(self):
        queryset = employee_records(EmployeeTransfer.objects.select_related(
            'employee', 'from_department', 'to_department'
        ), self.request.user)

        # 员工筛选
        employee_id = self.request.GET.get('employee_id')
        if employee_id:
            queryset = queryset.filter(employee_id=employee_id)

        # 状态筛选
        status = self.request.GET.get('status')
        if status:
            queryset = queryset.filter(status=status)

        return queryset.order_by('-created_at')


class EmployeeDimissionListView(CustomLoginRequiredMixin, ListView):
    """员工离职记录列表"""
    model = EmployeeDimission
    template_name = 'user/list.html'
    paginate_by = 20

    def get_queryset(self):
        queryset = employee_records(EmployeeDimission.objects.select_related('employee'), self.request.user)

        # 员工筛选
        employee_id = self.request.GET.get('employee_id')
        if employee_id:
            queryset = queryset.filter(employee_id=employee_id)

        # 状态筛选
        status = self.request.GET.get('status')
        if status:
            queryset = queryset.filter(status=status)

        return queryset.order_by('-created_at')


# API视图（保持与现有接口兼容）

class EmployeeListAPIView(CustomLoginRequiredMixin, PermissionRequiredMixin, View):
    """员工列表API - 保持与现有接口兼容"""

    permission_required = 'user.view_employee'

    def get(self, request):
        """获取员工列表"""
        try:
            page = int(request.GET.get('page', 1))
            limit = int(request.GET.get('limit', 20))
            department_id = request.GET.get('department_id') or request.GET.get('dept_id')
            department_id = int(department_id) if department_id else None
            status = request.GET.get('status') or None
            if not 1 <= page <= 1000000 or not 1 <= limit <= 200:
                raise ValueError
            if department_id is not None and not 0 <= department_id <= 2147483647:
                raise ValueError
            if status is not None and status not in {'-1', '0', '1', '2'}:
                raise ValueError
        except ValueError:
            return JsonResponse({'code': 400, 'msg': '员工筛选参数无效'}, status=400)
        keyword = request.GET.get('keyword', '')
        department_ids = visible_department_ids(request.user)
        if department_id is not None and department_ids is not None and department_id not in department_ids:
            return JsonResponse({'code': 403, 'msg': '无权查看该部门员工'}, status=403)
        queryset = filter_employees_by_department(Admin.objects.all(), request.user).order_by('-id')

        if keyword:
            queryset = queryset.filter(
                Q(username__icontains=keyword) |
                Q(name__icontains=keyword) |
                Q(job_number__icontains=keyword) |
                Q(mobile__icontains=keyword) |
                Q(email__icontains=keyword) |
                Q(pk__icontains=keyword)
            )

        if department_id is not None:
            queryset = queryset.filter(did=department_id)

        if status:
            queryset = queryset.filter(status=status)

        if employee_type := request.GET.get('employee_type'):
            queryset = queryset.filter(type=employee_type)

        # 获取部门名称映射，避免N+1查询
        total = queryset.count()
        employees = list(queryset[(page - 1) * limit:page * limit])
        department_map = dict(Department.objects.filter(pk__in={emp.did for emp in employees}).values_list('pk', 'name'))
        can_write = request.user.has_perm('user.change_employee') or request.user.has_perm('user.delete_employee')

        data = []
        for emp in employees:
            data.append({
                'id': emp.id,
                'username': emp.username,
                'name': emp.name,
                'job_number': emp.job_number,
                'mobile': emp.mobile,
                'email': emp.email,
                'thumb': emp.thumb or '/static/img/user-avatar.png',
                'department_name': department_map.get(emp.did, ''),
                'position_name': emp.position_name or '',
                'type': emp.type or '普通员工',
                'status': emp.status,
                'is_self': emp.pk == request.user.pk,
                'can_manage': can_write and can_manage_employee(request.user, emp),
                'entry_time': format_legacy_date(emp.entry_time),
                'create_time': format_legacy_datetime(emp.create_time),
                'last_login_time': format_legacy_datetime(emp.last_login_time),
            })

        response = JsonResponse({
            'code': 0,
            'msg': 'success',
            'count': total,
            'data': data
        })
        response['Cache-Control'] = 'no-store, max-age=0'
        response['Pragma'] = 'no-cache'
        return response


# 专项管理功能视图

class RewardPunishmentListView(CustomLoginRequiredMixin, PermissionRequiredMixin, View):
    """奖惩记录列表视图"""
    permission_required = 'user.view_reward_punishment'

    def get(self, request):
        # 检查是否是Ajax请求数据
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return self.get_data_list(request)
        # 普通页面请求返回HTML模板
        return render(request, 'user/reward_punishment_list.html')

    def get_data_list(self, request):
        """返回奖惩记录列表的JSON格式"""
        try:
            # 获取查询参数
            page = int(request.GET.get('page', 1))
            limit = int(request.GET.get('limit', 20))
            employee_id = request.GET.get('employee_id')
            rp_type = request.GET.get('type')

            # 构建查询条件
            queryset = employee_records(RewardPunishment.objects.select_related('employee'), request.user)

            # 员工筛选
            if employee_id:
                queryset = queryset.filter(employee_id=employee_id)

            # 类型筛选
            if rp_type:
                queryset = queryset.filter(type=rp_type)

            # 分页
            total = queryset.count()
            start = (page - 1) * limit
            end = start + limit
            records = queryset.order_by('-created_at')[start:end]

            # 构建返回数据
            data_list = []
            for record in records:
                data_list.append({
                    'id': record.id,
                    'employee_name': record.employee.username if record.employee else '',
                    'type': record.type,
                    'type_display': record.get_type_display(),
                    'amount': str(record.amount),
                    'reason': record.reason,
                    'created_at': record.created_at.strftime('%Y-%m-%d %H:%M') if record.created_at else '',
                    'remark': record.remark or ''
                })

            return JsonResponse({
                'code': 0,
                'msg': 'success',
                'count': total,
                'data': data_list
            }, json_dumps_params={'ensure_ascii': False})
        except Exception as e:
            return JsonResponse({
                'code': 1,
                'msg': f'获取数据失败: {str(e)}',
                'count': 0,
                'data': []
            })


class RewardPunishmentCreateView(EmployeeRecordScopeMixin, CustomLoginRequiredMixin, PermissionRequiredMixin, CreateView):
    """奖惩记录创建视图"""
    model = RewardPunishment
    form_class = RewardPunishmentForm
    template_name = 'user/reward_punishment_form.html'
    permission_required = 'user.add_reward_punishment'

    def form_valid(self, form):
        reward_punishment = form.save()
        return JsonResponse({
            'code': 0,
            'msg': '奖惩记录创建成功',
            'data': {'id': reward_punishment.id}
        })

    def form_invalid(self, form):
        return JsonResponse({
            'code': 1,
            'msg': '表单验证失败',
            'errors': form.errors
        })


class RewardPunishmentUpdateView(EmployeeRecordScopeMixin, CustomLoginRequiredMixin, PermissionRequiredMixin, UpdateView):
    """奖惩记录更新视图"""
    model = RewardPunishment
    form_class = RewardPunishmentForm
    template_name = 'user/reward_punishment_form.html'
    permission_required = 'user.change_reward_punishment'

    def form_valid(self, form):
        reward_punishment = form.save()
        return JsonResponse({
            'code': 0,
            'msg': '修改成功',
            'data': {'id': reward_punishment.id}
        })

    def form_invalid(self, form):
        return JsonResponse({
            'code': 1,
            'msg': '修改失败，请检查表单',
            'errors': form.errors
        })


class EmployeeCareListView(CustomLoginRequiredMixin, PermissionRequiredMixin, View):
    """员工关怀记录列表视图"""
    permission_required = 'user.view_employee_care'

    def get(self, request):
        # 检查是否是Ajax请求数据
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return self.get_data_list(request)
        # 普通页面请求返回HTML模板
        return render(request, 'user/employee_care_list.html')

    def get_data_list(self, request):
        """返回员工关怀记录列表的JSON格式"""
        try:
            # 获取查询参数
            page = int(request.GET.get('page', 1))
            limit = int(request.GET.get('limit', 20))
            employee_name = request.GET.get('employee_name')
            care_type = request.GET.get('care_type')
            care_date = request.GET.get('care_date')
            month = request.GET.get('month')

            # 构建查询条件
            queryset = employee_records(EmployeeCare.objects.select_related('employee'), request.user)

            # 员工姓名筛选
            if employee_name:
                queryset = queryset.filter(
                    employee__username__icontains=employee_name)

            # 关怀类型筛选
            if care_type:
                queryset = queryset.filter(care_type=care_type)

            # 关怀日期筛选
            if care_date:
                queryset = queryset.filter(care_date=care_date)

            # 月份筛选（用于本月生日员工和本月入职纪念）
            if month:
                # 如果是生日关怀，需要查询员工档案中的生日月份
                if care_type == 'birthday':
                    # 获取本月生日的员工ID列表
                    from django.db.models import Q
                    from apps.user.models import EmployeeFile

                    # 获取本月生日的员工ID
                    birthday_employee_ids = EmployeeFile.objects.filter(
                        birth_date__month=month
                    ).values_list('employee_id', flat=True)

                    # 筛选关怀记录
                    queryset = queryset.filter(
                        Q(care_type='birthday') &
                        Q(employee_id__in=birthday_employee_ids)
                    )
                # 如果是入职纪念，需要查询员工档案中的入职日期月份
                elif care_type == 'anniversary':
                    # 获取本月入职的员工ID列表
                    from apps.user.models import EmployeeFile

                    # 获取本月入职的员工ID
                    anniversary_employee_ids = EmployeeFile.objects.filter(
                        entry_date__month=month
                    ).values_list('employee_id', flat=True)

                    # 筛选关怀记录
                    queryset = queryset.filter(
                        Q(care_type='anniversary') &
                        Q(employee_id__in=anniversary_employee_ids)
                    )

            # 分页
            total = queryset.count()
            start = (page - 1) * limit
            end = start + limit
            records = queryset.order_by('-created_at')[start:end]

            # 构建返回数据
            data_list = []
            for record in records:
                data_list.append({
                    'id': record.id,
                    'employee_name': record.employee.username if record.employee else '',
                    'care_type': record.care_type,
                    'care_type_display': record.get_care_type_display(),
                    'title': record.title,
                    'content': record.content,
                    'care_date': record.care_date.strftime('%Y-%m-%d') if record.care_date else '',
                    'amount': str(record.amount) if record.amount else '',
                    'executor_name': record.executor.username if record.executor else '',
                    'created_at': record.created_at.strftime('%Y-%m-%d %H:%M') if record.created_at else '',
                    'remarks': record.remarks or ''
                })

            return JsonResponse({
                'code': 0,
                'msg': 'success',
                'count': total,
                'data': data_list
            }, json_dumps_params={'ensure_ascii': False})
        except Exception as e:
            return JsonResponse({
                'code': 1,
                'msg': f'获取数据失败: {str(e)}',
                'count': 0,
                'data': []
            })


class EmployeeCareCreateView(EmployeeRecordScopeMixin, CustomLoginRequiredMixin, PermissionRequiredMixin, CreateView):
    """员工关怀记录创建视图"""
    model = EmployeeCare
    form_class = EmployeeCareForm
    template_name = 'user/employee_care_form.html'
    permission_required = 'user.add_employee_care'

    def form_valid(self, form):
        # 设置执行人为当前用户
        form.instance.executor = self.request.user
        form.save()
        return JsonResponse({
            'success': True,
            'message': '员工关怀记录创建成功'
        })

    def form_invalid(self, form):
        return JsonResponse({
            'success': False,
            'message': '表单验证失败',
            'errors': form.errors
        })


class EmployeeCareUpdateView(EmployeeRecordScopeMixin, CustomLoginRequiredMixin, PermissionRequiredMixin, UpdateView):
    """员工关怀记录更新视图"""
    model = EmployeeCare
    form_class = EmployeeCareForm
    template_name = 'user/employee_care_form.html'
    permission_required = 'user.change_employee_care'

    def form_valid(self, form):
        employee_care = form.save()
        return JsonResponse({
            'code': 0,
            'msg': '员工关怀记录更新成功',
            'data': {'id': employee_care.id}
        })

    def form_invalid(self, form):
        return JsonResponse({
            'code': 1,
            'msg': '表单验证失败',
            'errors': form.errors
        })


class EmployeeContractListView(CustomLoginRequiredMixin, PermissionRequiredMixin, ListView):
    """员工合同列表视图"""
    model = EmployeeContract
    template_name = 'user/list.html'
    paginate_by = 20
    permission_required = 'user.view_employee_contract'

    def get_queryset(self):
        queryset = employee_records(EmployeeContract.objects.select_related('employee'), self.request.user)

        # 员工筛选
        employee_id = self.request.GET.get('employee_id')
        if employee_id:
            queryset = queryset.filter(employee_id=employee_id)

        # 合同状态筛选
        status = self.request.GET.get('status')
        if status:
            queryset = queryset.filter(status=status)

        return queryset.order_by('-created_at')


class EmployeeContractDetailView(EmployeeRecordScopeMixin, CustomLoginRequiredMixin, PermissionRequiredMixin, DetailView):
    """员工合同详情视图"""
    model = EmployeeContract
    template_name = 'user/employee_contract_detail.html'
    context_object_name = 'contract'
    permission_required = 'user.view_employee_contract'


class EmployeeContractCreateView(EmployeeRecordScopeMixin, CustomLoginRequiredMixin, PermissionRequiredMixin, CreateView):
    """员工合同创建视图"""
    model = EmployeeContract
    form_class = EmployeeContractForm
    template_name = 'user/form.html'
    permission_required = 'user.add_employee_contract'

    def form_valid(self, form):
        employee_contract = form.save()
        return JsonResponse({
            'code': 0,
            'msg': '员工合同创建成功',
            'data': {'id': employee_contract.id}
        })

    def form_invalid(self, form):
        return JsonResponse({
            'code': 1,
            'msg': '表单验证失败',
            'errors': form.errors
        })


class EmployeeContractUpdateView(EmployeeRecordScopeMixin, CustomLoginRequiredMixin, PermissionRequiredMixin, UpdateView):
    """员工合同更新视图"""
    model = EmployeeContract
    form_class = EmployeeContractForm
    template_name = 'user/form.html'
    permission_required = 'user.change_employee_contract'

    def form_valid(self, form):
        employee_contract = form.save()
        return JsonResponse({
            'code': 0,
            'msg': '员工合同更新成功',
            'data': {'id': employee_contract.id}
        })

    def form_invalid(self, form):
        return JsonResponse({
            'code': 1,
            'msg': '表单验证失败',
            'errors': form.errors
        })


class RewardPunishmentDeleteView(CustomLoginRequiredMixin, PermissionRequiredMixin, View):
    """奖罚记录删除视图"""
    permission_required = 'user.delete_reward_punishment'

    def post(self, request, pk):
        try:
            reward_punishment = employee_records(RewardPunishment.objects.all(), request.user).get(pk=pk)
            reward_punishment.delete()
            return JsonResponse({
                'code': 0,
                'msg': '奖罚记录删除成功'
            })
        except RewardPunishment.DoesNotExist:
            return JsonResponse({
                'code': 1,
                'msg': '奖罚记录不存在'
            }, status=404)


class EmployeeCareDeleteView(CustomLoginRequiredMixin, PermissionRequiredMixin, View):
    """员工关怀记录删除视图"""
    permission_required = 'user.delete_employee_care'

    def post(self, request, pk):
        try:
            employee_care = employee_records(EmployeeCare.objects.all(), request.user).get(pk=pk)
            employee_care.delete()
            return JsonResponse({
                'code': 0,
                'msg': '员工关怀记录删除成功'
            })
        except EmployeeCare.DoesNotExist:
            return JsonResponse({
                'code': 1,
                'msg': '员工关怀记录不存在'
            }, status=404)


class EmployeeContractDeleteView(CustomLoginRequiredMixin, PermissionRequiredMixin, View):
    """员工合同删除视图"""
    permission_required = 'user.delete_employee_contract'

    def post(self, request, pk):
        try:
            contract = employee_records(EmployeeContract.objects.all(), request.user).get(pk=pk)
            contract.delete()
            return JsonResponse({
                'code': 0,
                'msg': '员工合同删除成功'
            })
        except EmployeeContract.DoesNotExist:
            return JsonResponse({
                'code': 1,
                'msg': '合同不存在'
            }, status=404)


class EmployeeCenterView(CustomLoginRequiredMixin, DetailView):
    """员工个人中心视图"""
    model = Admin
    template_name = 'user/center.html'
    context_object_name = 'employee'

    def get_object(self):
        # 获取当前登录用户
        return self.request.user

    def get_queryset(self):
        return super().get_queryset().prefetch_related('secondary_departments')

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        employee = self.object

        context['primary_department'] = Department.objects.filter(
            id=employee.did).first() if employee.did else None
        context['manager'] = Admin.objects.filter(
            id=employee.pid).first() if employee.pid else None
        context['entry_time_display'] = format_legacy_date(employee.entry_time) or '-'
        context['last_login_time_display'] = (
            format_legacy_datetime(employee.last_login_time) or '从未登录'
        )

        # 获取员工档案信息
        try:
            context['employee_file'] = EmployeeFile.objects.get(
                employee=employee)
        except EmployeeFile.DoesNotExist:
            context['employee_file'] = None

        # 获取员工合同信息
        context['contracts'] = EmployeeContract.objects.filter(
            employee=employee
        ).order_by('-created_at')[:5]

        # 获取奖惩记录
        context['reward_punishment_records'] = RewardPunishment.objects.filter(
            employee=employee
        ).order_by('-created_at')[:5]

        return context


class EmployeeCenterUpdateView(CustomLoginRequiredMixin, UpdateView):
    """员工个人中心更新视图"""
    model = Admin
    form_class = PersonalProfileForm
    template_name = 'user/center_form.html'

    def get_object(self):
        # 获取当前登录用户
        return self.request.user

    def form_valid(self, form):
        employee = form.save(commit=False)
        employee.save(update_fields=form.fields)
        return JsonResponse({
            'code': 0, 'msg': '个人信息更新成功', 'data': {'id': employee.id},
        })

    def form_invalid(self, form):
        return JsonResponse({
            'code': 1,
            'msg': '表单验证失败',
            'form_errors': form.errors
        })


# 工具函数

def get_employee_statistics():
    """获取员工统计信息"""
    total_employees = Admin.objects.filter(is_superuser=False).count()
    active_employees = Admin.objects.filter(
        status=1, is_superuser=False).count()
    inactive_employees = Admin.objects.filter(
        status=0, is_superuser=False).count()
    dimission_employees = Admin.objects.filter(
        status=2, is_superuser=False).count()

    return {
        'total': total_employees,
        'active': active_employees,
        'inactive': inactive_employees,
        'dimission': dimission_employees
    }
