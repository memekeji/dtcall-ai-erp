from django.shortcuts import render, get_object_or_404
from django.views.generic import ListView
from django.contrib.auth.mixins import PermissionRequiredMixin
from .models import Department
from .forms import DepartmentForm
from django.core.serializers.json import DjangoJSONEncoder
from django.db import transaction
import json
import logging
from functools import partial
from django.http import JsonResponse
from django.utils.decorators import method_decorator
from django.contrib.auth.decorators import login_required
from django.views import View
from django.views.decorators.csrf import ensure_csrf_cookie
from django.middleware.csrf import get_token
from apps.common.views_utils import generic_form_view
from apps.user.decorators.permission_decorators import permission_required
from apps.user.department_scope import can_activate_department_roles, filter_departments_by_scope, filter_employees_by_department, visible_department_ids
from apps.user.models import Admin

logger = logging.getLogger(__name__)


def scoped_departments(user):
    return filter_departments_by_scope(Department.objects.all(), user)


def department_tree(departments):
    nodes = {dept.pk: {'id': dept.pk, 'title': dept.name, 'name': dept.name, 'children': []}
             for dept in departments}
    roots = []
    for dept in departments:
        parent = nodes.get(dept.pid)
        if parent is None:
            roots.append(nodes[dept.pk])
        else:
            parent['children'].append(nodes[dept.pk])
    return roots


@method_decorator(login_required, name='dispatch')
@method_decorator(ensure_csrf_cookie, name='dispatch')
class DepartmentListView(PermissionRequiredMixin, ListView):
    model = Department
    template_name = 'department/list.html'
    context_object_name = 'departments'
    paginate_by = 20  # 添加分页功能
    permission_required = 'department.view_department'

    def get_queryset(self):
        # 获取查询集并添加搜索功能
        queryset = scoped_departments(self.request.user)
        # 检查是否有搜索参数
        search = self.request.GET.get('search', '')
        if search:
            queryset = queryset.filter(name__icontains=search)

        return queryset.order_by('level', 'sort', 'id')

    def get_context_data(self, ** kwargs):
        context = super().get_context_data(**kwargs)
        get_token(self.request)
        # 获取顶级部门并构建树形结构字典
        context['department_tree'] = department_tree(list(scoped_departments(self.request.user).order_by('sort', 'id')))
        # 将搜索参数添加到上下文，用于在模板中显示
        context['search'] = self.request.GET.get('search', '')
        return context

@login_required
@permission_required('department.add_department')
def department_create(request):
    """创建部门视图"""
    return generic_form_view(
        request,
        Department,
        partial(DepartmentForm, operator=request.user),
        'department/form.html',
        'department_list',
        None
    )


@login_required
@permission_required('department.change_department')
@transaction.atomic
def department_update(request, pk):
    """更新部门视图"""
    get_object_or_404(scoped_departments(request.user).select_for_update(), pk=pk)
    return generic_form_view(
        request,
        Department,
        partial(DepartmentForm, operator=request.user),
        'department/form.html',
        'department_list',
        pk
    )


@login_required
def department_detail(request, pk):
    """部门详情视图"""
    departments = scoped_departments(request.user)
    department = get_object_or_404(departments, pk=pk)
    try:
        # 获取父部门信息
        parent_department = None
        if department.pid:
            parent_department = departments.filter(
                id=department.pid).first()

        # 获取子部门列表
        children_departments = departments.filter(
            pid=pk).order_by(
            'sort', 'id')

        # 获取负责人信息
        manager_info = None
        if department.manager and filter_employees_by_department(Admin.objects.filter(pk=department.manager_id), request.user).exists():
            manager_info = {
                'id': department.manager.id,
                'name': department.manager.name or department.manager.username,
                'mobile': department.manager.mobile or '未设置'
            }

        # 构建部门层级路径
        def get_department_path(dept_id):
            path = []
            current_id = dept_id
            seen = set()
            while current_id and current_id not in seen:
                seen.add(current_id)
                dept = departments.filter(id=current_id).first()
                if dept:
                    path.insert(0, {'id': dept.id, 'name': dept.name})
                    current_id = dept.pid
                else:
                    break
            return path

        department_path = get_department_path(pk)

        context = {
            'department': department,
            'parent_department': parent_department,
            'children_departments': children_departments,
            'manager_info': manager_info,
            'department_path': department_path,
            'is_detail': True  # 标记为详情页面
        }

        return render(request, 'department/detail.html', context)

    except Exception as e:
        logger.error(f"获取部门详情失败: {str(e)}")
        return JsonResponse({'code': 1, 'msg': '获取部门详情失败'})


@login_required
@permission_required('department.delete_department')
def department_delete(request, department_id):
    """删除部门视图"""
    if request.method == 'POST':
        try:
            department = scoped_departments(request.user).get(id=department_id)
            # 检查是否有子部门
            has_children = Department.objects.filter(
                pid=department_id).exists()
            if has_children:
                return JsonResponse({'code': 1, 'msg': '该部门下有子部门，无法删除'})
            if Admin.objects.filter(did=department_id).exists():
                return JsonResponse({'code': 1, 'msg': '请先迁移该部门员工'}, status=409)

            department.delete()  # 使用硬删除
            return JsonResponse({'code': 0, 'msg': '删除成功'})
        except Department.DoesNotExist:
            return JsonResponse({'code': 1, 'msg': '部门不存在'}, status=404)
        except Exception as e:
            logger.error(f"删除部门失败: {str(e)}")
            return JsonResponse({'code': 1, 'msg': f'删除失败: {str(e)}'})
    else:
        return JsonResponse({'code': 1, 'msg': '不支持的请求方法'}, status=405)


@login_required
def department_list_api(request):
    """部门列表API接口"""
    # 获取所有部门并按照层级和排序正确排序
    departments = scoped_departments(request.user).select_related('manager').prefetch_related('department_groups__group').order_by('level', 'sort', 'id')
    visible_ids = visible_department_ids(request.user)

    # 创建部门ID到部门对象的映射，用于快速查找父部门
    dept_map = {}
    for dept in departments:
        dept_map[dept.id] = dept

    # 计算部门层级
    data = []
    for dept in departments:
        # 获取父部门名称
        parent_name = ''
        if dept.pid:
            parent_dept = dept_map.get(dept.pid)
            if parent_dept:
                parent_name = parent_dept.name

        # 获取负责人名称和电话
        leader_name = ''
        leader_phone = ''
        if dept.manager and (visible_ids is None or dept.manager.did in visible_ids):
            # 增强健壮性，确保正确显示中文名称
            # 先检查name字段是否有值且不为空字符串
            if hasattr(
                    dept.manager,
                    'name') and dept.manager.name and dept.manager.name.strip():
                leader_name = dept.manager.name.strip()
            # 如果name为空，再尝试使用username
            elif hasattr(dept.manager, 'username'):
                leader_name = dept.manager.username
            # 获取负责人电话
            if hasattr(dept.manager, 'mobile'):
                leader_phone = dept.manager.mobile or ''

        # 计算层级
        level = dept.level + 1

        # 获取部门已分配的角色（使用DepartmentGroup模型）
        department_group_roles = dept.department_groups.all()
        # 获取角色名称列表
        role_names = [dg.group.name for dg in department_group_roles]

        data.append({
            'id': dept.id,
            'name': dept.name,  # 使用name字段
            'parent_id': dept.pid if dept.pid in dept_map else 0,
            'parent_name': parent_name,
            'leader_name': leader_name,
            'leader_phone': leader_phone,  # 添加负责人电话
            'sort': dept.sort,
            'status': dept.status,
            'code': dept.code or '',
            'phone': dept.phone or '',
            'is_active': dept.is_active,
            'level': level,
            'roles': role_names,  # 添加部门已分配角色名称列表
            'role_count': len(role_names)  # 添加角色数量
        })
    return JsonResponse({'code': 0, 'data': data})


@login_required
def department_tree_api(request):
    """部门树API接口，用于获取部门层级结构"""
    return JsonResponse({'code': 0, 'data': department_tree(list(scoped_departments(request.user).order_by('sort', 'id')))})


@login_required
def department_employees_api(request, department_id):
    """根据部门ID获取员工列表API"""
    get_object_or_404(scoped_departments(request.user), pk=department_id)
    try:
        # 获取指定部门的所有员工
        employees = Admin.objects.filter(did=department_id, status=1)

        # 构建员工列表
        employee_list = []
        for emp in employees:
            employee_list.append({
                'id': emp.id,
                'name': emp.name or emp.username,
                'username': emp.username,
                'mobile': emp.mobile or '',
                'position_name': emp.position_name or '',
                'job_number': emp.job_number or ''
            })

        return JsonResponse({'code': 0, 'data': employee_list})
    except Exception as e:
        logger.error(f"获取部门员工列表失败: {str(e)}")
        return JsonResponse({'code': 1, 'msg': '获取员工列表失败'})

# AJAX视图：生成部门代码


@method_decorator(login_required, name='dispatch')
class DepartmentCodeGenerateView(PermissionRequiredMixin, View):
    """部门编号生成"""
    permission_required = 'department.view_department'

    def has_permission(self):
        user = self.request.user
        if not user or not user.is_authenticated:
            return False
        if getattr(user, 'is_superuser', False):
            return True
        return user.has_perm('department.add_department') or user.has_perm(
            'department.change_department')

    def post(self, request):
        try:
            data = json.loads(request.body)
            department_name = data.get('name', '').strip()
            parent_id = data.get('pid', 0)
            parent_id = int(parent_id or 0)
            if parent_id and not scoped_departments(request.user).filter(pk=parent_id).exists():
                return JsonResponse({'code': 404, 'msg': '上级部门不存在'}, status=404)

            if not department_name:
                return JsonResponse({'code': 1, 'msg': '部门名称不能为空'})

            # 创建临时的Department实例用于代码生成
            from .models import Department
            temp_department = Department()
            temp_department.name = department_name
            temp_department.pid = int(parent_id) if parent_id else 0

            # 调用表单中的代码生成逻辑
            from .forms import DepartmentForm
            form = DepartmentForm()

            # 生成部门代码
            code = form._generate_department_code(temp_department)

            return JsonResponse(
                {'code': 0, 'msg': 'success', 'data': {'code': code}})

        except Exception as e:
            return JsonResponse({'code': 1, 'msg': str(e)})

# AJAX视图：根据部门获取负责人列表


@method_decorator(login_required, name='dispatch')
class DepartmentManagersView(PermissionRequiredMixin, View):
    """获取部门负责人列表"""
    permission_required = 'department.view_department'

    def get(self, request):
        department_id = request.GET.get('pid')  # 前端发送的是pid参数

        # 导入正确的Admin模型
        # 如果department_id为空或0，显示所有用户
        if not department_id or department_id == '0':
            managers = filter_employees_by_department(Admin.objects.filter(status=1), request.user)
        else:
            try:
                # 显示该部门内的用户
                managers = filter_employees_by_department(Admin.objects.filter(did=department_id, status=1), request.user)
            except Exception as e:
                return JsonResponse({'code': 1, 'msg': str(e)})

        manager_list = [
            # 优先显示姓名，如果没有则显示用户名
            {'id': manager.id, 'name': manager.name or manager.username}
            for manager in managers
        ]

        return JsonResponse(
            {'code': 0, 'msg': 'success', 'data': manager_list})

# AJAX视图：获取负责人联系电话


@method_decorator(login_required, name='dispatch')
class ManagerPhoneView(PermissionRequiredMixin, View):
    """获取负责人联系电话"""
    permission_required = 'department.view_department'

    def get(self, request):
        manager_id = request.GET.get('manager_id')

        if not manager_id:
            return JsonResponse({'code': 1, 'msg': '负责人ID不能为空'})

        # 导入正确的Admin模型
        from apps.user.models import Admin

        try:
            manager = filter_employees_by_department(Admin.objects.all(), request.user).get(id=manager_id)
            phone = manager.mobile or ''  # Admin模型只有mobile字段

            return JsonResponse({'code': 0, 'msg': 'success', 'data': phone})

        except Admin.DoesNotExist:
            return JsonResponse({'code': 1, 'msg': '负责人不存在'})
        except Exception as e:
            return JsonResponse({'code': 1, 'msg': str(e)})

# 树形选择器页面


@method_decorator(login_required, name='dispatch')
class ManagerSelectView(PermissionRequiredMixin, View):
    """部门负责人树形选择器"""
    permission_required = 'department.view_department'

    def get(self, request):
        # 获取所有部门数据
        departments = list(scoped_departments(request.user).order_by('sort', 'id'))

        # 获取所有用户数据
        users = filter_employees_by_department(Admin.objects.filter(status=1), request.user).values(
            'id', 'username', 'name', 'mobile', 'did')

        # 获取部门名称映射
        dept_names = {dept.id: dept.name for dept in departments}

        # 构建用户数据
        user_list = []
        for user in users:
            user_list.append({
                'id': user['id'],
                'name': user['name'] or user['username'],
                'employee_id': user['username'],
                'department_id': user['did'] or 0,
                'department_name': dept_names.get(user['did'], '未分配部门'),
                'phone': user['mobile'] or ''
            })

        context = {
            'departments': json.dumps(department_tree(departments), cls=DjangoJSONEncoder),
            'users': json.dumps(user_list, cls=DjangoJSONEncoder)
        }

        return render(request, 'adm/department/manager_select.html', context)


"""
部门角色关联管理视图
"""


@method_decorator(login_required, name='dispatch')
class DepartmentChangeStatusView(PermissionRequiredMixin, View):
    """修改部门状态（启用/禁用）"""
    permission_required = 'user.toggle_department_status'

    @transaction.atomic
    def post(self, request, department_id):
        department = get_object_or_404(scoped_departments(request.user).select_for_update(), pk=department_id)
        """修改部门状态"""
        try:
            # 获取状态参数
            status = request.POST.get('status', None)
            if status is None:
                return JsonResponse({'code': 1, 'msg': '状态参数不能为空'})

            # 转换状态为整数
            try:
                status = int(status)
                if status not in [0, 1]:
                    return JsonResponse({'code': 1, 'msg': '状态值只能是0或1'})
            except ValueError:
                return JsonResponse({'code': 1, 'msg': '状态值必须是数字'})

            if status == 1 and department.status != 1 and not can_activate_department_roles(request.user, department.pk):
                return JsonResponse({'code': 403, 'msg': '不能恢复超出本人权限范围的部门角色'}, status=403)

            # 获取部门对象
            # 同时更新status和is_active字段，确保数据一致性
            department.status = status
            department.is_active = (status == 1)
            department.save()

            return JsonResponse({'code': 0, 'msg': '操作成功'})

        except Exception as e:
            logger.error(f"修改部门状态失败: {str(e)}")
            return JsonResponse({'code': 1, 'msg': '操作失败'})
