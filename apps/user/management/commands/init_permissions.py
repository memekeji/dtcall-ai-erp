"""
权限初始化命令
根据权限管理详细设计文档创建系统权限节点
"""
from django.core.management.base import BaseCommand
from django.contrib.auth.models import Group, Permission
from django.contrib.contenttypes.models import ContentType
from django.db import transaction
from apps.user.config.permission_nodes import (
    PERMISSION_NODES,
    get_permission_metadata,
)
from apps.user.models.permission import GroupExtension


PERMISSION_CONTENT_TYPE = {
    'app_label': 'user',
    'model': 'permission',
}

DEFAULT_ADMIN_ROLE = {
    'name': '管理员',
    'description': '系统默认管理员角色，拥有全部菜单与按钮操作权限。',
}


class Command(BaseCommand):
    help = '根据权限管理详细设计文档初始化系统权限节点'

    def add_arguments(self, parser):
        parser.add_argument(
            '--force',
            action='store_true',
            help='强制重新创建所有权限（删除现有权限）',
        )
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='预览模式，不实际创建权限',
        )

    def handle(self, *args, **options):
        self.verbosity = options.get('verbosity', 1)
        if options['dry_run']:
            self.stdout.write(self.style.WARNING('=== 预览模式，不会实际创建任何权限 ===\n'))
            self._preview_permissions()
        elif options['force']:
            self.stdout.write(self.style.WARNING(
                '=== 警告：强制模式将删除现有权限并重新创建 ==='))
            confirm = input('\n确认继续？(yes/no): ')
            if confirm.lower() != 'yes':
                self.stdout.write(self.style.ERROR('操作已取消'))
                return
            with transaction.atomic():
                self._clear_permissions()
                permissions, _ = self._create_permissions()
                self._create_default_admin_role(permissions, reset=True)
        else:
            with transaction.atomic():
                permissions, new_codes = self._create_permissions()
                self._create_default_admin_role(permissions, new_codes=new_codes)

    def _write(self, message, style=None):
        if self.verbosity > 0:
            self.stdout.write(style(message) if style else message)

    def _clear_permissions(self):
        """清除现有的自定义权限"""
        self._write('\n清除现有自定义权限...')
        content_type = self._get_permission_content_type()
        deleted_count, _ = Permission.objects.filter(
            content_type=content_type
        ).delete()
        self._write(
            f'已删除 {deleted_count} 个自定义权限', self.style.SUCCESS)

    def _get_permission_content_type(self):
        return ContentType.objects.get_or_create(**PERMISSION_CONTENT_TYPE)[0]

    def _flatten_permissions(self):
        permissions = []

        def collect_permissions(
                node_key,
                node_data,
                module_key,
                module_name,
                parent_names=None):
            parent_names = parent_names or []
            current_names = parent_names + [node_data['name']]

            for permission in node_data.get('permissions', []):
                metadata = get_permission_metadata(
                    permission['codename'], permission['name'])
                permissions.append({
                    **permission,
                    **metadata,
                    'module_key': module_key,
                    'module_name': module_name,
                    'page_key': node_key,
                    'page_name': node_data['name'],
                    'page_path': ' / '.join(current_names),
                })

            for child_key, child_data in node_data.get('children', {}).items():
                collect_permissions(
                    child_key,
                    child_data,
                    module_key,
                    module_name,
                    current_names,
                )

        for module_key, module_data in PERMISSION_NODES.items():
            collect_permissions(
                module_key,
                module_data,
                module_key,
                module_data['name'],
                [],
            )

        return permissions

    def _create_permissions(self):
        """创建权限"""
        content_type = self._get_permission_content_type()
        permissions = self._flatten_permissions()
        existing_permissions = {
            permission.codename: permission
            for permission in Permission.objects.filter(
                content_type=content_type,
                codename__in=[item['codename'] for item in permissions],
            )
        }
        permissions_to_create = []
        permissions_to_update = []
        for permission_data in permissions:
            permission = existing_permissions.get(permission_data['codename'])
            if permission is None:
                permissions_to_create.append(Permission(
                    codename=permission_data['codename'],
                    content_type=content_type,
                    name=permission_data['name'],
                ))
            elif permission.name != permission_data['name']:
                permission.name = permission_data['name']
                permissions_to_update.append(permission)

        if permissions_to_create:
            Permission.objects.bulk_create(
                permissions_to_create,
                ignore_conflicts=True,
            )
        if permissions_to_update:
            Permission.objects.bulk_update(permissions_to_update, ['name'])

        created_count = len(permissions_to_create)
        updated_count = len(permissions_to_update)
        self._write('\n' + '=' * 50)
        self._write(
            f'权限初始化完成！创建 {created_count} 个，更新 {updated_count} 个',
            self.style.SUCCESS,
        )
        self._write(f'总权限数: {len(permissions)}')
        return Permission.objects.filter(
            content_type=content_type,
            codename__in=[item['codename'] for item in permissions],
        ), [item.codename for item in permissions_to_create]

    def _create_default_admin_role(self, permissions, *, new_codes=(), reset=False):
        group, created = Group.objects.get_or_create(
            name=DEFAULT_ADMIN_ROLE['name'])
        if reset:
            group.permissions.set(permissions)
        elif created:
            group.permissions.add(*permissions)
        elif new_codes:
            group.permissions.add(*permissions.filter(codename__in=new_codes))
        if reset or (new_codes and not created):
            from apps.user.views.group_permission_view import clear_permission_cache_for_group
            transaction.on_commit(lambda: clear_permission_cache_for_group(group.pk))
        GroupExtension.objects.get_or_create(group=group, defaults={'description': DEFAULT_ADMIN_ROLE['description']})
        action_text = '创建' if created else '更新'
        if self.verbosity > 0:
            self._write(
                f"{action_text}默认管理员角色: {group.name}，当前 {group.permissions.count()} 个权限",
                self.style.SUCCESS,
            )

    def _preview_permissions(self):
        self.stdout.write('=== 权限创建预览 ===\n')
        permissions = self._flatten_permissions()
        module_summary = {}

        for permission in permissions:
            module_summary.setdefault(permission['module_name'], 0)
            module_summary[permission['module_name']] += 1
            self.stdout.write(
                f"- {permission['page_path']} / {permission['category']} / "
                f"{permission['name']} ({permission['codename']})")

        self.stdout.write('\n=== 模块汇总 ===')
        for module_name, count in module_summary.items():
            self.stdout.write(f'{module_name}: {count} 个权限')
        self.stdout.write(f'\n总计 {len(permissions)} 个权限节点')
