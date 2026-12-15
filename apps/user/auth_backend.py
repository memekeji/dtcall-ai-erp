"""
自定义认证后端
用于处理Admin模型的权限检查
"""

import logging
from itertools import islice

from django.contrib.auth.backends import ModelBackend
from django.contrib.auth.models import Group
from django.core.cache import cache

from apps.user.config.permission_nodes import ADVANCED_FINANCE_MENUS, PERMISSION_NODES
from apps.user.models import Admin

logger = logging.getLogger('django')

AUTH_CACHE_TIMEOUT = 5 * 60

# The role editor configures user.* nodes. These older module checks and grants
# refer to the same operations, not to a general app-label wildcard.
LEGACY_ROLE_PERMISSIONS = {
    'user.view_admin': 'user.view_employee',
    'user.view_disk_index': 'user.view_disk',
    'marketing.view_marketingcampaign': 'user.view_ai_robot',
    'finance.view_statistics': 'user.view_statistics',
    **{f'ai.{action}_{model}': f'user.{action}_{code}'
       for model, code in (('aimodelconfig', 'model_config'), ('aiknowledgebase', 'knowledge_base'),
                           ('aiworkflow', 'ai_workflow'))
       for action in ('view', 'add', 'change', 'delete')},
    **{f'marketing.{code}': f'user.{code}' for code in (
        'view_channelcredential', 'add_channelcredential', 'change_channelcredential',
        'add_marketingcampaign', 'change_marketingcampaign',
    )},
    **{f'message.{entry["codename"]}': f'user.{entry["codename"]}'
       for key in ('conversation_center', 'message_center', 'message_preference', 'message_stats')
       for entry in PERMISSION_NODES['personal']['children'][key]['permissions']},
    **{f'department.{action}_department': f'user.{action}_department'
       for action in ('view', 'add', 'change', 'delete')},
    **{f'finance.{action}_{model}': f'user.{action}_{role_code}'
       for model, role_code in (('payment', 'payment'), ('invoice', 'invoice'),
                                ('expense', 'reimbursement'), ('income', 'payment_receive'))
       for action in ('view', 'add', 'change', 'delete', 'approve', 'submit')},
    **{f'finance.{action}_{code}': f'user.{action}_{code}'
       for code, _ in ADVANCED_FINANCE_MENUS.values()
       for action in ('view', 'add', 'change', 'delete')},
    **{f'finance.{code}': f'user.{code}' for code in (
        'view_invoicerequest', 'add_invoicerequest', 'change_invoicerequest', 'view_orderfinancerecord',
    )},
}


def effective_role_permissions(permissions):
    permissions = set(permissions)
    for legacy, configured in LEGACY_ROLE_PERMISSIONS.items():
        if legacy in permissions or configured in permissions:
            permissions.update((legacy, configured))
    return permissions


def clear_user_permission_cache(user_id, department_id=None):
    clear_user_permission_caches(((user_id, department_id),))


def clear_user_permission_caches(user_departments):
    version = cache.get('menu_cache_version', 1)
    users = iter(user_departments)
    while batch := list(islice(users, 1000)):
        keys = []
        for user_id, department_id in batch:
            keys.extend((
                f'user_dept_groups_{user_id}_{department_id}',
                f'user_all_groups_{user_id}',
                f'user_group_perms_{user_id}',
                f'user_perms_{user_id}',
                f'user_all_perms_{user_id}',
                f'menus_user_{user_id}',
                f'menus_user_{user_id}_v{version}',
                f'dashboard_menu_{user_id}',
            ))
        cache.delete_many(keys)


class AdminAuthBackend(ModelBackend):
    """
    自定义认证后端，处理Admin模型的权限检查
    支持部门角色权限继承
    """

    def _get_user_department_groups(self, user_obj):
        """
        获取用户所属部门的角色
        仅获取用户直接所属部门的角色，不继承上级部门的权限
        """
        if not user_obj or not user_obj.is_authenticated:
            return set()

        if not hasattr(user_obj, 'did') or not user_obj.did:
            return set()

        cache_key = f'user_dept_groups_{user_obj.id}_{user_obj.did}'
        cached = cache.get(cache_key)
        if cached is not None:
            return cached

        try:
            department_groups = Group.objects.filter(
                department_groups__department_id=user_obj.did,
                department_groups__department__status=1,
            ).exclude(extension__status=False)
            department_group_ids = set(department_groups.values_list('id', flat=True))
            cache.set(cache_key, department_group_ids, AUTH_CACHE_TIMEOUT)
            return department_group_ids
        except Exception as e:
            logger.error(f"获取用户部门角色失败: {e}")

        cache.set(cache_key, set(), AUTH_CACHE_TIMEOUT)
        return set()

    def _get_all_user_groups(self, user_obj):
        """
        获取用户的所有角色（包括个人角色和部门角色）
        """
        if not user_obj or not user_obj.is_authenticated:
            return set()

        cache_key = f'user_all_groups_{user_obj.id}'
        cached = cache.get(cache_key)
        if cached is not None:
            return cached

        user_groups = set()
        if hasattr(user_obj, 'groups'):
            user_groups = {group.id for group in user_obj.groups.all()}

        department_groups = self._get_user_department_groups(user_obj)

        all_groups = user_groups | department_groups

        cache.set(cache_key, all_groups, AUTH_CACHE_TIMEOUT)
        return all_groups

    def authenticate(self, request, username=None, password=None, **kwargs):
        """
        认证用户，返回Admin实例
        统一使用pwd字段进行密码验证
        """
        try:
            user = Admin.objects.get(username=username)

            if user.status != 1:
                return None

            if not user.is_active:
                user.is_active = True
                user.save()

            from django.contrib.auth.hashers import check_password
            # 统一使用pwd字段进行密码验证
            if check_password(password, user.pwd):
                user.backend = 'apps.user.auth_backend.AdminAuthBackend'
                return user
        except Admin.DoesNotExist:
            return None
        return None

    def get_user(self, user_id):
        """
        根据user_id获取用户实例
        """
        try:
            user = Admin.objects.get(pk=user_id)

            if user.status != 1:
                return None

            if not user.is_active:
                user.is_active = True
                user.save()

            user.backend = 'apps.user.auth_backend.AdminAuthBackend'
            return user
        except Admin.DoesNotExist:
            return None
        except Exception:
            return None

    def has_perm(self, user_obj, perm, obj=None):
        """
        检查用户是否有权限
        """
        if not user_obj:
            return False

        is_active = getattr(user_obj, 'status', 0) == 1

        if not is_active:
            return False

        if getattr(user_obj, 'is_superuser', False):
            return True

        if '.' not in perm:
            return False

        all_permissions = self.get_all_permissions(user_obj, obj)

        if '*' in all_permissions:
            return True

        return perm in all_permissions or LEGACY_ROLE_PERMISSIONS.get(perm) in all_permissions

    def has_module_perms(self, user_obj, app_label):
        """
        检查用户是否有权限访问整个应用
        """
        if not user_obj:
            return False

        is_active = getattr(user_obj, 'status', 0) == 1

        if not is_active:
            return False

        if getattr(user_obj, 'is_superuser', False):
            return True

        all_permissions = self.get_all_permissions(user_obj)

        if '*' in all_permissions:
            return True

        for perm in all_permissions:
            if perm.startswith(f'{app_label}.'):
                return True

        return False

    def get_group_permissions(self, user_obj, obj=None):
        """
        获取用户组权限（包括部门角色权限）
        """
        if not user_obj:
            return set()

        is_active = getattr(user_obj, 'status', 0) == 1

        if not is_active:
            return set()

        if getattr(user_obj, 'is_superuser', False):
            return set(['*'])

        cache_key = f'user_group_perms_{user_obj.id}'
        cached = cache.get(cache_key)
        if cached is not None:
            return cached

        all_group_ids = self._get_all_user_groups(user_obj)

        groups = Group.objects.filter(id__in=all_group_ids).exclude(extension__status=False)
        permissions = {f'{app}.{code}' for app, code in groups.values_list(
            'permissions__content_type__app_label', 'permissions__codename',
        ) if code}

        cache.set(cache_key, permissions, AUTH_CACHE_TIMEOUT)
        return permissions

    def get_user_permissions(self, user_obj, obj=None):
        """
        获取用户个人权限
        """
        if not user_obj:
            return set()

        is_active = getattr(user_obj, 'status', 0) == 1

        if not is_active:
            return set()

        if getattr(user_obj, 'is_superuser', False):
            return set(['*'])

        cache_key = f'user_perms_{user_obj.id}'
        cached = cache.get(cache_key)
        if cached is not None:
            return cached

        permissions = set()
        if hasattr(user_obj, 'user_permissions'):
            for perm in user_obj.user_permissions.all():
                perm_str = f"{perm.content_type.app_label}.{perm.codename}"
                permissions.add(perm_str)

        cache.set(cache_key, permissions, AUTH_CACHE_TIMEOUT)
        return permissions

    def get_all_permissions(self, user_obj, obj=None):
        """
        获取用户所有权限（包括个人权限、角色权限和部门角色权限）
        """
        if not user_obj:
            return set()

        is_active = getattr(user_obj, 'status', 0) == 1

        if not is_active:
            return set()

        if getattr(user_obj, 'is_superuser', False):
            return set(['*'])

        cache_key = f'user_all_perms_{user_obj.id}'
        cached = cache.get(cache_key)
        if cached is not None:
            return effective_role_permissions(cached)

        user_permissions = self.get_user_permissions(user_obj, obj)
        group_permissions = self.get_group_permissions(user_obj, obj)

        all_permissions = user_permissions | group_permissions

        cache.set(cache_key, all_permissions, AUTH_CACHE_TIMEOUT)
        return effective_role_permissions(all_permissions)
