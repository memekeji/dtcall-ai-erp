from django.apps import AppConfig
from django.db.models.signals import post_migrate


class UserConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'apps.user'
    verbose_name = '用户管理'

    def ready(self):
        from . import signals  # noqa: F401
        post_migrate.connect(
            init_permission_basic_data_after_migrate,
            sender=self,
            dispatch_uid='apps.user.init_permission_basic_data_after_migrate',
        )


def init_permission_basic_data_after_migrate(sender, **kwargs):
    if sender.name != 'apps.user' or kwargs.get('using') != 'default':
        return

    from django.core.management import call_command
    call_command('init_permissions', verbosity=0)
