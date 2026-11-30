from django.views import View
from django.http import JsonResponse
from django.shortcuts import render
from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin
from django.contrib.auth.models import Group
from django.db import transaction
from apps.user.models.permission import DepartmentGroup
from apps.department.models import Department
from apps.user.auth_backend import clear_user_permission_cache
from apps.user.department_scope import filter_departments_by_scope
from apps.user.models import Admin
from .role_assignment_views import can_change_role_assignments


class DepartmentRoleManagementView(
        LoginRequiredMixin, PermissionRequiredMixin, View):
    """部门角色管理视图"""
    permission_required = ('user.manage_department_role', 'user.change_role')

    def has_permission(self):
        user = self.request.user
        return (
            user.has_perm('user.manage_department_role') or
            (self.request.method in {'GET', 'HEAD'} and user.has_perm('user.change_role'))
        )

    def get(self, request, department_id):
        """获取部门角色管理页面"""
        try:
            # 获取部门信息
            department = filter_departments_by_scope(Department.objects.all(), request.user).get(id=department_id)

            # 获取所有角色
            roles = Group.objects.select_related('extension').order_by('name', 'id')

            # 获取部门已分配的角色
            department_roles = DepartmentGroup.objects.filter(
                department=department)
            department_role_ids = set(department_roles.values_list('group_id', flat=True))

            staff_list = list(Admin.objects.filter(did=department_id, status=1).prefetch_related('groups__extension'))
            inherited_roles = [role for role in roles if department.status == 1 and
                               role.id in department_role_ids and getattr(getattr(role, 'extension', None), 'status', True)]
            inherited_role_ids = {role.id for role in inherited_roles}
            user_roles = []
            for staff in staff_list:
                direct_roles = list(staff.groups.all())
                direct_role_ids = {role.id for role in direct_roles}
                staff_roles = direct_roles + [
                    role for role in inherited_roles
                    if role.id not in direct_role_ids
                ]
                user_roles.append({
                    'user': staff,
                    'roles': staff_roles,
                    'inherited_role_ids': inherited_role_ids - direct_role_ids,
                })

            return render(request, 'permission/department_role.html', {
                'department': department,
                'roles': roles,  # 与模板变量名匹配
                'department_role_ids': department_role_ids,
                'isInIframe': True,
                'staff_count': len(staff_list),
                'user_roles': user_roles,
                'can_manage_department_roles': request.user.has_perm('user.manage_department_role'),
                'can_assign_user_roles': request.user.has_perm('user.change_role'),
            })
        except Department.DoesNotExist:
            return JsonResponse({'code': 404, 'msg': '部门不存在'}, status=404)

    def post(self, request, department_id):
        """更新部门角色分配"""
        try:
            # 获取选中的角色ID列表
            raw_role_ids = request.POST.getlist('department_role_ids[]', [])
            if any(not role_id.isascii() or not role_id.isdecimal() or len(role_id) > 18 for role_id in raw_role_ids):
                return JsonResponse({'code': 400, 'msg': '角色参数无效'}, status=400)
            selected_role_ids = {int(role_id) for role_id in raw_role_ids}
            roles = list(Group.objects.filter(id__in=selected_role_ids))
            if len(roles) != len(selected_role_ids):
                return JsonResponse({'code': 400, 'msg': '所选角色不存在'}, status=400)

            with transaction.atomic():
                department = filter_departments_by_scope(Department.objects.select_for_update(), request.user).get(pk=department_id)
                assignments = DepartmentGroup.objects.filter(department=department)
                previous_ids = set(assignments.values_list('group_id', flat=True))
                if not can_change_role_assignments(request.user, previous_ids, selected_role_ids):
                    return JsonResponse({'code': 403, 'msg': '不能分配或移除超出本人权限范围的角色'}, status=403)
                added_ids = selected_role_ids - previous_ids
                if Group.objects.filter(id__in=added_ids, extension__status=False).exists():
                    return JsonResponse({'code': 400, 'msg': '不能分配已停用的角色'}, status=400)
                assignments.exclude(group_id__in=selected_role_ids).delete()
                DepartmentGroup.objects.bulk_create([
                    DepartmentGroup(department=department, group=role)
                    for role in roles if role.id in added_ids
                ])

            for user in Admin.objects.filter(did=department_id).only('id'):
                clear_user_permission_cache(user.id, department_id)

            return JsonResponse({'code': 200, 'msg': '部门角色分配成功'})
        except Department.DoesNotExist:
            return JsonResponse({'code': 404, 'msg': '部门不存在'}, status=404)


class DepartmentRoleListAPIView(
        LoginRequiredMixin, PermissionRequiredMixin, View):
    """获取部门角色列表API"""
    permission_required = 'user.view_department'

    def get(self, request, department_id):
        """获取部门已分配的角色列表"""
        try:
            # 获取部门信息
            department = filter_departments_by_scope(Department.objects.all(), request.user).get(id=department_id)

            # 获取部门已分配的角色
            department_roles = DepartmentGroup.objects.filter(
                department=department).select_related('group')

            # 构建角色列表数据
            roles_data = [{
                    'id': dg.group.id,
                    'name': dg.group.name,
                    'description': dg.group.extension.description if hasattr(dg.group, 'extension') else ''
                } for dg in department_roles]

            return JsonResponse(
                {'code': 200, 'msg': '获取成功', 'data': roles_data})
        except Department.DoesNotExist:
            return JsonResponse({'code': 404, 'msg': '部门不存在'}, status=404)
