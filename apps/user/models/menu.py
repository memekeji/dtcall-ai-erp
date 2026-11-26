from django.db import models
from django.core.cache import cache
from django.db.models.signals import post_save, post_delete
from django.dispatch import receiver
from contextlib import contextmanager
from contextvars import ContextVar
import logging

logger = logging.getLogger(__name__)

MENU_CACHE_KEY_PREFIX = 'menu_cache_'
MENU_CACHE_VERSION_KEY = 'menu_cache_version'
MODULE_CACHE_VERSION_KEY = 'module_access_cache_version'
_menu_cache_invalidation_suspended = ContextVar(
    'menu_cache_invalidation_suspended', default=False)


@contextmanager
def suspend_menu_cache_invalidation():
    """Coalesce menu cache invalidations while a bulk transaction is running."""
    token = _menu_cache_invalidation_suspended.set(True)
    try:
        yield
    finally:
        _menu_cache_invalidation_suspended.reset(token)


def _bump_cache_version(cache_key):
    current_version = cache.get(cache_key, 1)
    next_version = int(current_version) + 1
    cache.set(cache_key, next_version, None)
    return next_version


def get_menu_cache_key(menu_id=None, tree=False):
    """生成菜单缓存键"""
    if menu_id is None:
        return f"{MENU_CACHE_KEY_PREFIX}all_menus"
    elif tree:
        return f"{MENU_CACHE_KEY_PREFIX}tree_{menu_id}"
    else:
        return f"{MENU_CACHE_KEY_PREFIX}item_{menu_id}"


def clear_menu_cache_data(menu_id=None):
    """使全部菜单与路径权限缓存立即失效，并返回新的缓存版本。"""
    try:
        next_version = _bump_cache_version(MENU_CACHE_VERSION_KEY)
        cache_keys = [
            get_menu_cache_key(),
            get_menu_cache_key(tree=True),
        ]
        if menu_id is not None:
            cache_keys.append(get_menu_cache_key(menu_id))
        cache.delete_many(cache_keys)
        logger.debug('菜单缓存版本已更新为 %s', next_version)
        return next_version
    except Exception as e:
        logger.error(f'清除菜单缓存失败：{e}')
        return None


def clear_module_access_cache_data():
    """Invalidate cached module access checks after module configuration changes."""
    try:
        return _bump_cache_version(MODULE_CACHE_VERSION_KEY)
    except Exception as error:
        logger.error('清除模块访问缓存失败：%s', error)
        return None


class Menu(models.Model):
    """菜单表"""
    id = models.AutoField(primary_key=True, verbose_name='ID')
    title = models.CharField(max_length=255, default='', verbose_name='菜单名称')
    src = models.CharField(max_length=255, default='', verbose_name='链接地址')
    icon = models.CharField(max_length=255, default='', verbose_name='图标')
    pid = models.ForeignKey(
        'self',
        blank=True,
        null=True,
        on_delete=models.CASCADE,
        verbose_name='父级菜单 id',
        related_name='submenus')
    sort = models.IntegerField(default=0, verbose_name='排序')
    status = models.IntegerField(default=1, verbose_name='状态:1 正常，0 禁用')
    module = models.ForeignKey(
        'user.SystemModule',
        on_delete=models.CASCADE,
        default=1,
        verbose_name='所属模块',
        related_name='menus')
    create_time = models.DateTimeField(auto_now_add=True, verbose_name='创建时间')
    update_time = models.DateTimeField(auto_now=True, verbose_name='更新时间')

    class Meta:
        db_table = 'system_menu'
        verbose_name = '菜单'
        verbose_name_plural = verbose_name
        ordering = ['sort', 'id']

    def __str__(self):
        return self.title

    def is_available(self):
        """检查菜单是否可用"""
        return self.status == 1 and self.module and self.module.is_active


@receiver(post_save, sender=Menu)
@receiver(post_delete, sender=Menu)
def clear_menu_cache_on_change(sender, **kwargs):
    """菜单保存或删除时清除菜单缓存（不清除会话缓存）"""
    if _menu_cache_invalidation_suspended.get():
        return
    clear_menu_cache_data()


# 为 SystemModule 添加信号处理器，当模块状态变化时清除菜单缓存
@receiver(post_save, sender='user.SystemModule')
def clear_menu_cache_on_module_save(sender, instance, created, **kwargs):
    """系统模块保存时清除菜单缓存"""
    if _menu_cache_invalidation_suspended.get():
        return
    clear_menu_cache_data()
    clear_module_access_cache_data()


@receiver(post_delete, sender='user.SystemModule')
def clear_menu_cache_on_module_delete(sender, **kwargs):
    """系统模块删除时清除菜单缓存"""
    if _menu_cache_invalidation_suspended.get():
        return
    clear_menu_cache_data()
    clear_module_access_cache_data()
