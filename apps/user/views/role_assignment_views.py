from django.contrib.auth.models import Group, Permission
from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin
from django.db import transaction
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.views import View

from apps.user.department_scope import check_employee_management, filter_employees_by_department
from apps.user.models import Admin


def can_change_role_assignments(operator, previous_ids, next_ids):
    if operator.is_superuser:
        return True
    changed_ids = set(previous_ids) ^ set(next_ids)
    permissions = Permission.objects.filter(group__in=changed_ids).values_list(
        'content_type__app_label', 'codename',
    )
    return all(operator.has_perm(f'{app}.{code}') for app, code in permissions)


class UserRoleListAPIView(LoginRequiredMixin, PermissionRequiredMixin, View):
    permission_required = 'user.change_role'

    def get(self, request, user_id):
        user = get_object_or_404(filter_employees_by_department(Admin.objects.all(), request.user), pk=user_id)
        roles = user.groups.order_by('id').values('id', 'name')
        inherited = Group.objects.filter(
            department_groups__department_id=user.did,
            department_groups__department__status=1,
        ).exclude(extension__status=False).order_by('name').values('id', 'name')
        return JsonResponse({'code': 200, 'msg': '获取成功', 'data': list(roles), 'inherited': list(inherited)})


class UserRoleAssignmentAPIView(LoginRequiredMixin, PermissionRequiredMixin, View):
    permission_required = 'user.change_role'

    def post(self, request):
        user_id = request.POST.get('user_id', '')
        if not user_id.isascii() or not user_id.isdecimal() or len(user_id) > 18:
            return JsonResponse({'code': 400, 'msg': '用户参数无效'}, status=400)
        raw_role_ids = request.POST.getlist('role_ids[]', [])
        if any(not role_id.isascii() or not role_id.isdecimal() or len(role_id) > 18 for role_id in raw_role_ids):
            return JsonResponse({'code': 400, 'msg': '角色参数无效'}, status=400)

        role_ids = {int(role_id) for role_id in raw_role_ids}
        roles = list(Group.objects.filter(id__in=role_ids))
        if len(roles) != len(role_ids):
            return JsonResponse({'code': 400, 'msg': '所选角色不存在'}, status=400)

        with transaction.atomic():
            user = get_object_or_404(filter_employees_by_department(Admin.objects.select_for_update(), request.user), pk=int(user_id))
            check_employee_management(request.user, user)
            previous_ids = set(user.groups.values_list('id', flat=True))
            if not can_change_role_assignments(request.user, previous_ids, role_ids):
                return JsonResponse({'code': 403, 'msg': '不能分配或移除超出本人权限范围的角色'}, status=403)
            if Group.objects.filter(id__in=role_ids - previous_ids, extension__status=False).exists():
                return JsonResponse({'code': 400, 'msg': '不能分配已停用的角色'}, status=400)
            user.groups.set(roles)
        return JsonResponse({'code': 200, 'msg': '角色分配成功'})
