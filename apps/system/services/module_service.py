from dataclasses import dataclass

from django.db import transaction

from apps.user.models import SystemLog, SystemModule


PROTECTED_MODULE_CODES = {'system', 'user'}

MODULE_DEPENDENCIES = {
    'contract': {'approval'},
    'finance': {'approval'},
    'personal': {'approval'},
}


class ModuleStateError(ValueError):
    pass


@dataclass(frozen=True)
class ModuleStateDescriptor:
    is_protected: bool
    dependency_reason: str
    blocking_reason: str


def _module_label(code):
    module = SystemModule.objects.filter(code=code).only('name').first()
    return module.name if module else code


def describe_module_state(module):
    dependencies = sorted(MODULE_DEPENDENCIES.get(module.code, set()))
    dependency_reason = ''
    if dependencies:
        labels = '、'.join(_module_label(code) for code in dependencies)
        dependency_reason = f'{module.name}依赖{labels}'

    if module.code in PROTECTED_MODULE_CODES:
        blocking_reason = '核心模块为系统运行所必需，不能关闭'
    else:
        dependent_codes = [
            code for code, required in MODULE_DEPENDENCIES.items()
            if module.code in required
        ]
        active_dependents = SystemModule.objects.filter(
            code__in=dependent_codes, is_active=True
        ).values_list('name', flat=True)
        names = list(active_dependents)
        blocking_reason = (
            f"{('、'.join(names))}正在使用该模块" if names else ''
        )

    return ModuleStateDescriptor(
        is_protected=module.code in PROTECTED_MODULE_CODES,
        dependency_reason=dependency_reason,
        blocking_reason=blocking_reason,
    )


def _validate_state_change(module, is_active):
    if not is_active:
        if module.code in PROTECTED_MODULE_CODES:
            raise ModuleStateError(f'{module.name}是核心模块，不能禁用')

        dependent_codes = [
            code for code, required in MODULE_DEPENDENCIES.items()
            if module.code in required
        ]
        active_dependents = list(SystemModule.objects.filter(
            code__in=dependent_codes, is_active=True
        ).values_list('name', flat=True))
        if active_dependents:
            raise ModuleStateError(
                f"无法禁用{module.name}，{'、'.join(active_dependents)}仍在使用该模块"
            )

        active_children = list(module.systemmodule_set.filter(
            is_active=True
        ).values_list('name', flat=True))
        if active_children:
            raise ModuleStateError(
                f"无法禁用{module.name}，子模块{'、'.join(active_children)}仍处于启用状态"
            )
        return

    dependency_codes = set(MODULE_DEPENDENCIES.get(module.code, set()))
    if module.parent_id:
        dependency_codes.add(module.parent.code)
    disabled_dependencies = list(SystemModule.objects.filter(
        code__in=dependency_codes, is_active=False
    ).values_list('name', flat=True))
    if disabled_dependencies:
        raise ModuleStateError(
            f"无法启用{module.name}，请先启用{'、'.join(disabled_dependencies)}"
        )


@transaction.atomic
def set_module_active(
    module,
    is_active,
    *,
    actor=None,
    ip_address='',
    user_agent='',
):
    locked_module = SystemModule.objects.select_for_update().get(pk=module.pk)
    desired_state = bool(is_active)
    _validate_state_change(locked_module, desired_state)

    if locked_module.is_active == desired_state:
        return locked_module

    locked_module.is_active = desired_state
    locked_module.save(update_fields=['is_active'])
    from apps.user.models.menu import clear_menu_cache_data
    clear_menu_cache_data()

    action_name = '启用' if desired_state else '禁用'
    SystemLog.objects.create(
        user=actor if getattr(actor, 'is_authenticated', False) else None,
        log_type='update',
        module='功能模块管理',
        action=f'{action_name}功能模块：{locked_module.name}',
        content=f'模块代码：{locked_module.code}；状态：{action_name}',
        ip_address=ip_address or '127.0.0.1',
        user_agent=user_agent or '',
    )
    return locked_module
