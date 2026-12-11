from django.apps import AppConfig
from django.core.management.base import CommandError
from django.db.models.signals import post_migrate


def sync_system_menus_after_migrate(sender, **kwargs):
    if sender.name != 'apps.system' or kwargs.get('using') != 'default':
        return
    from apps.system.menu_sync import sync_menus_from_config
    if sync_menus_from_config(delete_extra=False)['errors']:
        raise CommandError('系统菜单同步失败，请检查服务端日志')


class SystemConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'apps.system'
    verbose_name = '系统管理'

    def ready(self):
        from django.conf import settings
        from apps.system.release_guard import verify_runtime
        verify_runtime(settings.BASE_DIR)
        post_migrate.connect(
            sync_system_menus_after_migrate,
            sender=self,
            dispatch_uid='apps.system.sync_system_menus_after_migrate',
        )
