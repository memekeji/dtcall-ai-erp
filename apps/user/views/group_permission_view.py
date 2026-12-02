"""
角色管理视图模块
支持根据权限管理详细设计文档精确控制权限
"""
import json
from collections import defaultdict
from django.views import View
from django.http import JsonResponse
from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin
from django.contrib.auth.models import Group, Permission
from django.shortcuts import render
from django.core.exceptions import ObjectDoesNotExist
from django.db.models import Q
from django.db import transaction

from apps.user.auth_backend import clear_user_permission_cache, LEGACY_ROLE_PERMISSIONS
from apps.user.models import Admin
from apps.user.models.permission import DepartmentGroup
from apps.user.models.menu import Menu
from apps.user.config.permission_nodes import (
    PERMISSION_NODES,
    get_permission_metadata,
)
from apps.system.middleware.data_permission_middleware import (
    DataScopeFilter,
    PermissionChecker
)
from apps.system.context_processors import _normalize_permission, menu_permission_requirement


def _menu_entry_codes(menu):
    codes = menu_permission_requirement(menu)
    if not codes:
        return ()
    if isinstance(codes, str):
        codes = (codes,)
    return tuple(LEGACY_ROLE_PERMISSIONS.get(code, code) for code in map(_normalize_permission, codes))


def _resolve_permission_id_by_codename(codename, permission_cache=None):
    if not codename:
        return None
    if isinstance(codename, (list, tuple, set)):
        return None
    if permission_cache is None:
        permission_cache = {}
    normalized_codename = (
        codename.split('.', 1)[1] if '.' in codename else codename
    )
    if normalized_codename in permission_cache:
        return permission_cache[normalized_codename]
    permission = Permission.objects.filter(
        content_type__app_label='user', content_type__model='permission',
        codename=normalized_codename,
    ).only('id').first()
    permission_cache[normalized_codename] = (
        permission.id if permission else None
    )
    return permission_cache[normalized_codename]


def _configured_code(permission):
    code = f'{permission.content_type.app_label}.{permission.codename}'
    return LEGACY_ROLE_PERMISSIONS.get(code, code)


def clear_permission_cache_for_group(group_id):
    """清除角色相关的所有权限缓存

    Args:
        group_id: 角色ID
    """
    try:
        group = Group.objects.get(id=group_id)

        department_ids = DepartmentGroup.objects.filter(
            group=group,
        ).values_list('department_id', flat=True)
        users = Admin.objects.filter(
            Q(groups=group) | Q(did__in=department_ids),
        ).distinct().only('id', 'did')

        # 清除每个用户的菜单缓存
        for user in users:
            clear_user_permission_cache(user.id, user.did)

        return True
    except Group.DoesNotExist:
        return False


class GroupPermissionView(LoginRequiredMixin, PermissionRequiredMixin, View):
    """角色权限配置"""
    permission_required = 'user.config_role_permission'

    def get(self, request, pk):
        """获取角色权限配置页面"""
        try:
            group = Group.objects.get(id=pk)
            catalog = self._get_all_defined_permission_nodes()
            granted = {_configured_code(perm) for perm in group.permissions.select_related('content_type')}
            group_permission_ids = [item['id'] for item in catalog if item['full_codename'] in granted]
            permission_summary = self._build_permission_summary(
                group_permission_ids, catalog)

            try:
                extension = group.extension
                group.description = extension.description
            except ObjectDoesNotExist:
                group.description = ''

            menu_tree = self._build_menu_tree(group_permission_ids)

            return render(request, 'permission/role_permission.html', {
                'group': group,
                'group_permission_ids': group_permission_ids,
                'permission_summary': permission_summary,
                'menu_tree': menu_tree,
                'isInIframe': True
            })

        except Group.DoesNotExist:
            return JsonResponse({'code': 404, 'msg': '角色不存在'}, status=404)

    def post(self, request, pk):
        """更新角色权限"""
        try:
            raw_ids = request.POST.getlist('permissions[]')
            if any(not pid.isascii() or not pid.isdecimal() or len(pid) > 19 for pid in raw_ids):
                return JsonResponse({'code': 400, 'msg': '权限参数无效'}, status=400)
            selected_ids = {int(pid) for pid in raw_ids}
            catalog = {item['id']: item['full_codename'] for item in self._get_all_defined_permission_nodes()}
            if selected_ids - catalog.keys():
                return JsonResponse({'code': 400, 'msg': '权限目录已更新，请刷新后重试'}, status=400)

            with transaction.atomic():
                group = Group.objects.select_for_update().get(pk=pk)
                old = list(group.permissions.select_related('content_type'))
                managed_codes = set(catalog.values())
                selected_codes = {catalog[pid] for pid in selected_ids}
                old_codes = {_configured_code(perm) for perm in old} & managed_codes
                if not request.user.is_superuser and not (
                    (old_codes ^ selected_codes) <= request.user.get_all_permissions()
                ):
                    return JsonResponse({'code': 403, 'msg': '不能修改超出本人权限范围的授权'}, status=403)
                unmanaged_ids = {perm.id for perm in old if _configured_code(perm) not in managed_codes}
                group.permissions.set(selected_ids | unmanaged_ids)
            clear_permission_cache_for_group(group.id)

            return JsonResponse({
                'code': 200,
                'msg': '权限配置成功',
                'data': {
                    'permissions_count': len(selected_ids),
                    'added': len(selected_codes - old_codes),
                    'removed': len(old_codes - selected_codes),
                }
            })

        except Group.DoesNotExist:
            return JsonResponse({'code': 404, 'msg': '角色不存在'}, status=404)

    def _build_permission_summary(self, group_permission_ids, all_permissions):
        total = len(all_permissions)
        group_permission_ids = set(group_permission_ids)
        category_summary = defaultdict(lambda: {
            'name': '',
            'total': 0,
            'selected': 0,
            'order': 99,
        })

        for permission in all_permissions:
            category = permission['category']
            item = category_summary[category]
            item['name'] = category
            item['order'] = permission['category_order']
            item['total'] += 1
            if permission['id'] in group_permission_ids:
                item['selected'] += 1

        return {
            'total': total,
            'selected': len(group_permission_ids),
            'page_total': len([
                item for item in all_permissions
                if item['category'] == '页面权限'
            ]),
            'button_total': len([
                item for item in all_permissions
                if item['category'] == '按钮权限'
            ]),
            'categories': sorted(
                category_summary.values(),
                key=lambda item: item['order'],
            ),
        }

    def _get_all_defined_permission_nodes(self):
        content_permissions = {
            permission.codename: permission
            for permission in Permission.objects.filter(
                content_type__app_label='user', content_type__model='permission'
            ).select_related('content_type')
        }
        result = []
        seen_ids = set()

        def collect(
            node_key,
            node_data,
            module_key,
            module_name,
            parent_names=None,
        ):
            parent_names = parent_names or []
            current_names = parent_names + [node_data['name']]

            for permission_config in node_data.get('permissions', []):
                codename = permission_config['codename']
                permission = content_permissions.get(codename)
                if not permission or permission.id in seen_ids:
                    continue
                seen_ids.add(permission.id)
                metadata = get_permission_metadata(
                    codename, permission_config['name'])
                result.append({
                    **metadata,
                    'id': permission.id,
                    'codename': codename,
                    'full_codename': (
                        f'{permission.content_type.app_label}.{codename}'
                    ),
                    'name': permission_config['name'],
                    'module_key': module_key,
                    'module_name': module_name,
                    'page_key': node_key,
                    'page_name': node_data['name'],
                    'page_path': ' / '.join(current_names),
                })

            for child_key, child_data in node_data.get('children', {}).items():
                collect(
                    child_key,
                    child_data,
                    module_key,
                    module_name,
                    current_names,
                )

        for module_key, module_data in PERMISSION_NODES.items():
            collect(module_key, module_data, module_key, module_data['name'])

        return sorted(
            result,
            key=lambda item: (
                item['module_name'],
                item['page_path'],
                item['category_order'],
                item['weight'],
                item['id'],
            ),
        )

    def _get_permission_id_by_codename(self, codename, permission_cache=None):
        return _resolve_permission_id_by_codename(codename, permission_cache)

    def _get_menu_permission_codename(self, menu):
        codes = _menu_entry_codes(menu)
        return codes[0] if codes else None

    def _build_menu_tree(self, group_permission_ids):
        """构建菜单树结构，包含权限信息和菜单路径

        Args:
            group_permission_ids: 角色已有的权限ID列表

        Returns:
            菜单树结构列表，包含menu_path信息用于显示面包屑
        """
        menus = Menu.objects.filter(status=1).order_by('sort', 'id')

        permission_cache = {}

        def get_menu_permission_id(menu):
            perm_codename = self._get_menu_permission_codename(menu)
            return self._get_permission_id_by_codename(
                perm_codename, permission_cache)

        def build_tree(parent_id=None, path=None):
            if path is None:
                path = []

            tree = []
            for menu in menus:
                if menu.pid_id == parent_id:
                    current_path = path + [menu.title]

                    view_perm_id = get_menu_permission_id(menu)

                    menu_data = {
                        'id': menu.id,
                        'title': menu.title,
                        'src': menu.src,
                        'icon': menu.icon,
                        'sort': menu.sort,
                        'permission_required': self._get_menu_permission_codename(
                            menu),
                        'view_permission_id': view_perm_id,
                        'has_view_permission': (
                            view_perm_id in group_permission_ids
                            if view_perm_id else False
                        ),
                        'menu_path': json.dumps(current_path, ensure_ascii=False),
                        'expanded': len(current_path) <= 2,
                        'children': build_tree(menu.id, current_path)
                    }
                    tree.append(menu_data)
            return tree

        return build_tree(None)


class MenuPermissionsAPIView(LoginRequiredMixin, PermissionRequiredMixin, View):
    """菜单权限API视图

    根据权限管理详细设计文档提供菜单权限查询接口
    返回指定菜单的查看权限和相关操作权限
    """
    permission_required = 'user.config_role_permission'

    def get(self, request, menu_id):
        try:
            menu = Menu.objects.get(pk=menu_id)
            group_id = request.GET.get('group_id')
            if group_id:
                if not group_id.isascii() or not group_id.isdecimal() or len(group_id) > 18:
                    return JsonResponse({'code': 400, 'msg': '角色参数无效'}, status=400)
                group = Group.objects.get(pk=int(group_id))
                granted = {_configured_code(perm) for perm in group.permissions.select_related('content_type')}
            else:
                granted = request.user.get_all_permissions()
        except Group.DoesNotExist:
            return JsonResponse({'code': 404, 'msg': '角色不存在'}, status=404)
        except Menu.DoesNotExist:
            return JsonResponse({'code': 404, 'msg': '菜单不存在'}, status=404)

        catalog = GroupPermissionView()._get_all_defined_permission_nodes()
        by_code = {item['full_codename']: item for item in catalog}
        entry_codes = _menu_entry_codes(menu)
        section_codes = set(entry_codes)
        if not menu.src or menu.src == 'javascript:;':
            children = defaultdict(list)
            for item in Menu.objects.filter(status=1).only('id', 'pid', 'src'):
                children[item.pid_id].append(item)
            seen = {menu.id}
            pending = children[menu.id][:]
            while pending:
                item = pending.pop()
                if item.id in seen:
                    continue
                seen.add(item.id)
                section_codes.update(_menu_entry_codes(item))
                pending.extend(children[item.id])
        pages = {by_code[code]['page_path'] for code in section_codes if code in by_code}

        def with_grant(item):
            return {**item, 'checked': '*' in granted or item['full_codename'] in granted}

        entry = by_code.get(entry_codes[0]) if entry_codes else None
        related = {}
        for item in catalog:
            if item is not entry and item['page_path'] in pages:
                related.setdefault(item['page_name'], {}).setdefault(item['category'], []).append(with_grant(item))

        return JsonResponse({'code': 200, 'msg': 'success', 'data': {
            'menu_id': menu.id, 'menu_title': menu.title,
            'menu_code': entry['page_key'] if entry else None,
            'view_permission': with_grant(entry) if entry else None, 'permissions': related,
        }})


class DataPermissionAPIView(LoginRequiredMixin, View):
    """数据权限API视图

    提供数据权限范围查询和数据过滤功能
    确保用户只能访问其权限范围内的数据
    """

    def get(self, request):
        """获取当前用户的数据权限信息"""
        try:
            user = request.user

            if not user.is_authenticated:
                return JsonResponse({
                    'code': 401,
                    'msg': '用户未登录'
                })

            data_scope = DataScopeFilter.get_user_data_scope(user)

            return JsonResponse({
                'code': 200,
                'msg': 'success',
                'data': {
                    'user_id': user.id,
                    'username': user.username,
                    'is_superuser': user.is_superuser,
                    'data_scope': data_scope
                }
            })

        except Exception as e:
            return JsonResponse({
                'code': 500,
                'msg': f'获取数据权限信息失败: {str(e)}'
            })

    def post(self, request):
        """过滤QuerySet数据

        请求参数:
            - model_path: 模型路径 (如 'customer.Customer')
            - queryset_json: QuerySet的JSON表示（包含filters）
        """
        try:
            user = request.user

            if not user.is_authenticated:
                return JsonResponse({
                    'code': 401,
                    'msg': '用户未登录'
                })

            from django.db import models

            model_path = request.POST.get('model_path')
            filters_json = request.POST.get('filters', '{}')

            if not model_path:
                return JsonResponse({
                    'code': 400,
                    'msg': '缺少模型路径参数'
                })

            import json
            filters = json.loads(filters_json) if filters_json else {}

            try:
                app_label, model_name = model_path.split('.')
                model = models.get_model(app_label, model_name)

                if model is None:
                    return JsonResponse({
                        'code': 404,
                        'msg': f'模型 {model_path} 不存在'
                    })

                queryset = model.objects.all()

                if not user.is_superuser:
                    queryset = DataScopeFilter.filter_queryset(
                        user,
                        queryset,
                        scope_field=filters.get(
                            'scope_field', 'created_by_id'),
                        department_field=filters.get(
                            'department_field', 'department_id')
                    )

                data = [{
                    'id': obj.id,
                    'str': str(obj)
                } for obj in queryset[:100]]

                return JsonResponse({
                    'code': 200,
                    'msg': 'success',
                    'data': {
                        'count': queryset.count(),
                        'results': data
                    }
                })

            except ValueError as ve:
                return JsonResponse({
                    'code': 400,
                    'msg': f'模型路径格式错误: {str(ve)}'
                })

        except Exception as e:
            return JsonResponse({
                'code': 500,
                'msg': f'数据过滤失败: {str(e)}'
            })


class PermissionCheckAPIView(LoginRequiredMixin, View):
    """权限检查API视图

    提供细粒度的权限检查功能
    """

    def get(self, request):
        """检查用户是否拥有指定权限

        请求参数:
            - permission_code: 权限代码 (如 'view_customer')
            - resource_type: 资源类型 (如 'customer')
            - operation: 操作类型 (如 'view', 'add', 'change', 'delete', 'approve')
        """
        try:
            user = request.user

            if not user.is_authenticated:
                return JsonResponse({
                    'code': 401,
                    'msg': '用户未登录'
                })

            permission_code = request.GET.get('permission_code')
            resource_type = request.GET.get('resource_type')
            operation = request.GET.get('operation')

            if permission_code:
                has_permission = PermissionChecker.can_operate(
                    user, permission_code)
                return JsonResponse({
                    'code': 200,
                    'msg': 'success',
                    'data': {
                        'permission_code': permission_code,
                        'has_permission': has_permission
                    }
                })

            elif resource_type and operation:
                method_name = f'can_{operation}'
                if hasattr(PermissionChecker, method_name):
                    checker = getattr(PermissionChecker, method_name)
                    has_permission = checker(user, resource_type)
                    return JsonResponse({
                        'code': 200,
                        'msg': 'success',
                        'data': {
                            'resource_type': resource_type,
                            'operation': operation,
                            'has_permission': has_permission
                        }
                    })
                else:
                    return JsonResponse({
                        'code': 400,
                        'msg': f'不支持的操作类型: {operation}'
                    })

            else:
                return JsonResponse({
                    'code': 400,
                    'msg': '缺少权限检查参数'
                })

        except Exception as e:
            return JsonResponse({
                'code': 500,
                'msg': f'权限检查失败: {str(e)}'
            })
