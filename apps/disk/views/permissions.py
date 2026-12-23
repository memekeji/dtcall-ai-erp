from django.shortcuts import render, get_object_or_404, redirect
from django.http import JsonResponse
from django.conf import settings
from ..models import DiskFile, DiskFolder
from ._shared import (
    BaseDiskView, add_no_cache_headers, ensure_modern_disk_ui,
    get_permission_target_params, get_permission_target_item,
    get_item_permission_level, normalize_permission_level,
    build_department_tree,
)
from apps.user.models import Admin as User
from apps.department.models import Department

import json
import logging

logger = logging.getLogger('apps.disk.views')


class PermissionManageView(BaseDiskView):
    def get(self, request):
        modern_redirect = ensure_modern_disk_ui(request)
        if modern_redirect:
            return add_no_cache_headers(modern_redirect)
        item_type, item_id = get_permission_target_params(request)
        if not item_id or item_type not in ['file', 'folder']:
            return JsonResponse({'code': 1, 'msg': '参数错误'})
        item = get_permission_target_item(request, item_type, item_id)
        item_name = item.name
        item_type_name = '文件' if item_type == 'file' else '文件夹'
        shared_users = item.shared_users.all()
        shared_departments = item.shared_departments.all()
        user_department_map = {}
        for user in shared_users:
            dept_name = '无部门'
            if getattr(user, 'did', None):
                dept = Department.objects.filter(id=user.did).first()
                if dept:
                    dept_name = dept.name
            setattr(user, 'department_name', dept_name)
            user_department_map[user.id] = dept_name
        context = {
            'item': item, 'item_type': item_type,
            'item_name': item_name, 'item_type_name': item_type_name,
            'shared_users': shared_users, 'shared_departments': shared_departments,
            'user_department_map': user_department_map,
            'shared_user_count': shared_users.count(),
            'shared_dept_count': shared_departments.count(),
        }
        permission_level = get_item_permission_level(item)
        for user in shared_users:
            setattr(user, 'permission_level', permission_level)
        for department in shared_departments:
            setattr(department, 'permission_level', permission_level)
        response = render(request, 'disk/permission_manage.html', context)
        response['X-Disk-UI-Version'] = 'modern-permission-v2'
        return add_no_cache_headers(response)


class PermissionManageLegacyView(BaseDiskView):
    def get(self, request):
        item_type, item_id = get_permission_target_params(request)
        if not item_id or item_type not in ['file', 'folder']:
            return JsonResponse({'code': 1, 'msg': '参数错误'})
        return redirect(f'/disk/permission/?type={item_type}&id={item_id}')


class UserPermissionView(BaseDiskView):
    def post(self, request):
        try:
            item_type, item_id = get_permission_target_params(request)
            permissions = request.POST.get('permissions')
            if not all([item_type, item_id]) or item_type not in ['file', 'folder']:
                return JsonResponse({'code': 1, 'msg': '参数错误'})
            item = get_permission_target_item(request, item_type, item_id)
            if permissions:
                permission_list = json.loads(permissions)
                for perm in permission_list:
                    user_id = perm.get('user_id')
                    permission_level = normalize_permission_level(
                        perm.get('permission_level', get_item_permission_level(item))
                    )
                    if user_id:
                        user = get_object_or_404(User, id=user_id)
                        if user not in item.shared_users.all():
                            item.shared_users.add(user)
                        if get_item_permission_level(item) != permission_level:
                            item.permission_level = permission_level
                            item.save(update_fields=['permission_level', 'update_time'])
                        self.log_operation(request, 'permission',
                                           file=item if item_type == 'file' else None,
                                           folder=item if item_type == 'folder' else None,
                                           description=f'设置用户权限: {user.username} ({permission_level})')
            else:
                user_id = request.POST.get('user_id')
                permission_level = normalize_permission_level(
                    request.POST.get('permission_level', get_item_permission_level(item))
                )
                if not user_id:
                    return JsonResponse({'code': 1, 'msg': '参数错误'})
                user = get_object_or_404(User, id=user_id)
                if user not in item.shared_users.all():
                    item.shared_users.add(user)
                if get_item_permission_level(item) != permission_level:
                    item.permission_level = permission_level
                    item.save(update_fields=['permission_level', 'update_time'])
                self.log_operation(request, 'permission',
                                   file=item if item_type == 'file' else None,
                                   folder=item if item_type == 'folder' else None,
                                   description=f'设置用户权限: {user.username} ({permission_level})')
            return JsonResponse({'code': 0, 'msg': '权限设置成功'})
        except Exception as e:
            logger.error(f'设置用户权限失败: {str(e)}')
            return JsonResponse({'code': 1, 'msg': f'设置失败: {str(e)}'})


class UserPermissionRemoveView(BaseDiskView):
    def post(self, request):
        try:
            item_type = request.POST.get('item_type')
            item_id = request.POST.get('item_id')
            user_id = request.POST.get('user_id')
            if not all([item_type, item_id, user_id]) or item_type not in ['file', 'folder']:
                return JsonResponse({'code': 1, 'msg': '参数错误'})
            if item_type == 'file':
                item = get_object_or_404(DiskFile, id=item_id, owner=request.user, delete_time__isnull=True)
            else:
                item = get_object_or_404(DiskFolder, id=item_id, owner=request.user, delete_time__isnull=True)
            user = get_object_or_404(User, id=user_id)
            item.shared_users.remove(user)
            self.log_operation(request, 'permission',
                               file=item if item_type == 'file' else None,
                               folder=item if item_type == 'folder' else None,
                               description=f'移除用户权限: {user.username}')
            return JsonResponse({'code': 0, 'msg': '权限移除成功'})
        except Exception as e:
            logger.error(f'移除用户权限失败: {str(e)}')
            return JsonResponse({'code': 1, 'msg': f'移除失败: {str(e)}'})


class UserPermissionListView(BaseDiskView):
    def get(self, request):
        try:
            dept_id = request.GET.get('dept_id')
            if not dept_id:
                return JsonResponse({'code': 1, 'msg': '参数错误'})
            dept = get_object_or_404(Department, id=dept_id)
            users = User.objects.filter(did=dept_id)
            user_list = [{'id': u.id, 'username': u.username, 'name': u.name,
                          'department': {'id': dept.id, 'title': dept.name}} for u in users]
            return JsonResponse({'code': 0, 'msg': 'success', 'data': {'users': user_list}})
        except Exception as e:
            logger.error(f'获取部门用户列表失败: {str(e)}')
            return JsonResponse({'code': 1, 'msg': f'获取部门用户列表失败: {str(e)}'})


class ExistingPermissionUsersView(BaseDiskView):
    def get(self, request):
        try:
            item_type = request.GET.get('item_type')
            item_id = request.GET.get('item_id')
            if not all([item_type, item_id]) or item_type not in ['file', 'folder']:
                return JsonResponse({'code': 1, 'msg': '参数错误'})
            if item_type == 'file':
                item = get_object_or_404(DiskFile, id=item_id, owner=request.user, delete_time__isnull=True)
            else:
                item = get_object_or_404(DiskFolder, id=item_id, owner=request.user, delete_time__isnull=True)
            users = item.shared_users.all()
            user_list = []
            for user in users:
                dept_name = '无部门'
                if user.did:
                    try:
                        dept = Department.objects.get(id=user.did)
                        dept_name = dept.name
                    except Department.DoesNotExist:
                        pass
                user_list.append({'id': user.id, 'username': user.username, 'name': user.name,
                                   'department': {'id': user.did or 0, 'title': dept_name}})
            return JsonResponse({'code': 0, 'msg': 'success', 'data': {'users': user_list}})
        except Exception as e:
            logger.error(f'获取已有权限用户列表失败: {str(e)}')
            return JsonResponse({'code': 1, 'msg': f'获取已有权限用户列表失败: {str(e)}'})


class DeptPermissionView(BaseDiskView):
    def post(self, request):
        try:
            item_type, item_id = get_permission_target_params(request)
            permissions = request.POST.get('permissions')
            if not all([item_type, item_id]) or item_type not in ['file', 'folder']:
                return JsonResponse({'code': 1, 'msg': '参数错误'})
            item = get_permission_target_item(request, item_type, item_id)
            if permissions:
                permission_list = json.loads(permissions)
                for perm in permission_list:
                    dept_id = perm.get('dept_id')
                    permission_level = normalize_permission_level(
                        perm.get('permission_level', get_item_permission_level(item))
                    )
                    if dept_id:
                        dept = get_object_or_404(Department, id=dept_id)
                        if dept not in item.shared_departments.all():
                            item.shared_departments.add(dept)
                        if get_item_permission_level(item) != permission_level:
                            item.permission_level = permission_level
                            item.save(update_fields=['permission_level', 'update_time'])
                        self.log_operation(request, 'permission',
                                           file=item if item_type == 'file' else None,
                                           folder=item if item_type == 'folder' else None,
                                           description=f'设置部门权限: {dept.name} ({permission_level})')
            else:
                dept_id = request.POST.get('dept_id')
                permission_level = normalize_permission_level(
                    request.POST.get('permission_level', get_item_permission_level(item))
                )
                if not dept_id:
                    return JsonResponse({'code': 1, 'msg': '参数错误'})
                dept = get_object_or_404(Department, id=dept_id)
                if dept not in item.shared_departments.all():
                    item.shared_departments.add(dept)
                if get_item_permission_level(item) != permission_level:
                    item.permission_level = permission_level
                    item.save(update_fields=['permission_level', 'update_time'])
                self.log_operation(request, 'permission',
                                   file=item if item_type == 'file' else None,
                                   folder=item if item_type == 'folder' else None,
                                   description=f'设置部门权限: {dept.name} ({permission_level})')
            return JsonResponse({'code': 0, 'msg': '权限设置成功'})
        except Exception as e:
            logger.error(f'设置部门权限失败: {str(e)}')
            return JsonResponse({'code': 1, 'msg': f'设置失败: {str(e)}'})


class DeptPermissionRemoveView(BaseDiskView):
    def post(self, request):
        try:
            item_type, item_id = get_permission_target_params(request)
            dept_id = request.POST.get('dept_id')
            if not all([item_type, item_id, dept_id]) or item_type not in ['file', 'folder']:
                return JsonResponse({'code': 1, 'msg': '参数错误'})
            item = get_permission_target_item(request, item_type, item_id)
            dept = get_object_or_404(Department, id=dept_id)
            item.shared_departments.remove(dept)
            self.log_operation(request, 'permission',
                               file=item if item_type == 'file' else None,
                               folder=item if item_type == 'folder' else None,
                               description=f'移除部门权限: {dept.title}')
            return JsonResponse({'code': 0, 'msg': '权限移除成功'})
        except Exception as e:
            logger.error(f'移除部门权限失败: {str(e)}')
            return JsonResponse({'code': 1, 'msg': f'移除失败: {str(e)}'})


class ExistingPermissionDepartmentsView(BaseDiskView):
    def get(self, request):
        try:
            item_type, item_id = get_permission_target_params(request)
            if not all([item_type, item_id]) or item_type not in ['file', 'folder']:
                return JsonResponse({'code': 1, 'msg': '参数错误'})
            item = get_permission_target_item(request, item_type, item_id)
            departments = item.shared_departments.all()
            dept_list = [{'id': d.id, 'name': d.name, 'title': d.name} for d in departments]
            return JsonResponse({'code': 0, 'msg': 'success', 'data': {'departments': dept_list}})
        except Exception as e:
            logger.error(f'获取已有权限部门列表失败: {str(e)}')
            return JsonResponse({'code': 1, 'msg': f'获取已有权限部门列表失败: {str(e)}'})


class PermissionSaveView(BaseDiskView):
    def post(self, request):
        try:
            item_type, item_id = get_permission_target_params(request)
            is_public = request.POST.get('is_public') == 'true'
            if not all([item_type, item_id]) or item_type not in ['file', 'folder']:
                return JsonResponse({'code': 1, 'msg': '参数错误'})
            item = get_permission_target_item(request, item_type, item_id)
            item.is_public = is_public
            item.save(update_fields=['is_public', 'update_time'])
            self.log_operation(request, 'permission',
                               file=item if item_type == 'file' else None,
                               folder=item if item_type == 'folder' else None,
                               description=f'更新权限设置: 公开={is_public}')
            return JsonResponse({'code': 0, 'msg': '权限设置保存成功'})
        except Exception as e:
            logger.error(f'保存权限设置失败: {str(e)}')
            return JsonResponse({'code': 1, 'msg': f'保存失败: {str(e)}'})


class UserPermissionAddView(BaseDiskView):
    def get(self, request):
        modern_redirect = ensure_modern_disk_ui(request)
        if modern_redirect:
            return add_no_cache_headers(modern_redirect)
        item_type, item_id = get_permission_target_params(request)
        if not item_id or item_type not in ['file', 'folder']:
            return JsonResponse({'code': 1, 'msg': '参数错误'})
        item = get_permission_target_item(request, item_type, item_id)
        users = User.objects.exclude(id=request.user.id).order_by('did', 'username')
        departments = Department.objects.all().order_by('sort', 'id')
        dept_tree = build_department_tree(list(departments))
        context = {
            'item_type': item_type, 'item_id': item_id, 'item_name': item.name,
            'item_type_name': '文件' if item_type == 'file' else '文件夹',
            'users': users,
            'department_tree_json': json.dumps(dept_tree, ensure_ascii=False),
        }
        response = render(request, 'disk/permission_add_user.html', context)
        response['X-Disk-UI-Version'] = 'modern-permission-user-v2'
        return add_no_cache_headers(response)


class DeptPermissionAddView(BaseDiskView):
    def get(self, request):
        modern_redirect = ensure_modern_disk_ui(request)
        if modern_redirect:
            return add_no_cache_headers(modern_redirect)
        item_type, item_id = get_permission_target_params(request)
        if not item_id or item_type not in ['file', 'folder']:
            return JsonResponse({'code': 1, 'msg': '参数错误'})
        item = get_permission_target_item(request, item_type, item_id)
        departments = Department.objects.all().order_by('sort', 'id')
        context = {
            'item_type': item_type, 'item_id': item_id, 'item_name': item.name,
            'item_type_name': '文件' if item_type == 'file' else '文件夹',
            'departments': departments,
        }
        response = render(request, 'disk/permission_add_dept.html', context)
        response['X-Disk-UI-Version'] = 'modern-permission-dept-v2'
        return add_no_cache_headers(response)
