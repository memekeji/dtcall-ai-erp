from django.contrib.auth.models import Group
from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin
from django.db import transaction
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.views import View

from apps.user.auth_backend import clear_user_permission_cache
from apps.user.models import Admin


class UserRoleListAPIView(LoginRequiredMixin, PermissionRequiredMixin, View):
    permission_required = 'user.change_role'

    def get(self, request, user_id):
        user = get_object_or_404(Admin, pk=user_id)
        roles = user.groups.order_by('id').values('id', 'name')
        return JsonResponse({'code': 200, 'msg': '获取成功', 'data': list(roles)})


class UserRoleAssignmentAPIView(LoginRequiredMixin, PermissionRequiredMixin, View):
    permission_required = 'user.change_role'

    def post(self, request):
        user_id = request.POST.get('user_id', '')
        if not user_id.isdecimal():
            return JsonResponse({'code': 400, 'msg': '用户参数无效'}, status=400)
        user = get_object_or_404(Admin, pk=int(user_id))
        raw_role_ids = request.POST.getlist('role_ids[]', [])
        if any(not role_id.isdecimal() for role_id in raw_role_ids):
            return JsonResponse({'code': 400, 'msg': '角色参数无效'}, status=400)

        role_ids = {int(role_id) for role_id in raw_role_ids}
        roles = list(Group.objects.filter(id__in=role_ids))
        if len(roles) != len(role_ids):
            return JsonResponse({'code': 400, 'msg': '所选角色不存在'}, status=400)

        with transaction.atomic():
            user.groups.set(roles)
        clear_user_permission_cache(user.id, user.did)
        return JsonResponse({'code': 200, 'msg': '角色分配成功'})
