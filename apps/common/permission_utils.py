"""
公共权限工具 — 单一权威来源

提供:
  - LEGACY_ROLE_PERMISSIONS: 遗留角色权限映射（唯一副本，auth_backend 和 permission_guard 均从此导入）
  - effective_role_permissions: 双向展开权限候选集
  - permission_candidates: 给定权限码，返回等价候选码元组
  - user_has_permission: 判断用户是否持有指定权限码（含候选展开）
"""

import logging
from functools import lru_cache

from apps.user.config.permission_nodes import ADVANCED_FINANCE_MENUS, PERMISSION_NODES

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# LEGACY 角色权限映射（从 apps.user.auth_backend 迁入，唯一权威副本）
# ---------------------------------------------------------------------------

LEGACY_ROLE_PERMISSIONS: dict[str, str] = {
    'user.view_admin': 'user.view_employee',
    'user.view_disk_index': 'user.view_disk',
    'marketing.view_marketingcampaign': 'user.view_ai_robot',
    'finance.view_statistics': 'user.view_statistics',
    **{f'ai.{action}_{model}': f'user.{action}_{code}'
       for model, code in (
           ('aimodelconfig', 'model_config'),
           ('aiknowledgebase', 'knowledge_base'),
           ('aiworkflow', 'ai_workflow'),
       )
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
       for model, role_code in (
           ('payment', 'payment'),
           ('invoice', 'invoice'),
           ('expense', 'reimbursement'),
           ('income', 'payment_receive'),
       )
       for action in ('view', 'add', 'change', 'delete', 'approve', 'submit')},
    **{f'finance.{action}_{code}': f'user.{action}_{code}'
       for code, _ in ADVANCED_FINANCE_MENUS.values()
       for action in ('view', 'add', 'change', 'delete')},
    **{f'finance.{code}': f'user.{code}' for code in (
        'view_invoicerequest', 'add_invoicerequest', 'change_invoicerequest',
        'view_orderfinancerecord',
    )},
}


def effective_role_permissions(permissions: set) -> set:
    """双向展开权限集：LEGACY 映射两端任一命中即补全另一端。"""
    permissions = set(permissions)
    for legacy, configured in LEGACY_ROLE_PERMISSIONS.items():
        if legacy in permissions or configured in permissions:
            permissions.update((legacy, configured))
    return permissions


# ---------------------------------------------------------------------------
# permission_guard 专有别名（guard 迁入时保留，补充 LEGACY 未覆盖的条目）
# ---------------------------------------------------------------------------

_GUARD_ALIASES: dict[str, str] = {
    'user.view_employeefile': 'user.view_employee',
    'user.view_asset_brand': 'user.view_asset',
    'user.view_asset_category': 'user.view_asset',
    'user.add_asset_brand': 'user.add_asset',
    'user.add_asset_category': 'user.add_asset',
    'user.change_asset_brand': 'user.change_asset',
    'user.change_asset_category': 'user.change_asset',
    'user.delete_asset_brand': 'user.delete_asset',
    'user.delete_asset_category': 'user.delete_asset',
    'user.change_message': 'user.create_message',
    'approval.view_approvaltask': 'user.view_approval_request',
    'oa.view_meetingrecord': 'user.view_meeting_record',
    'system.view_document': 'user.view_document_view',
    'approval.view_approval': 'user.view_approval_request',
    'approval.view_approvalflow': 'user.view_approval_flow',
    'approval.change_approvalrecord': 'user.view_approval_request',
    'hrbp.view_jobposition': 'user.view_hrbp_positions',
    'hrbp.view_resumesubmission': 'user.view_hrbp_positions',
    'hrbp.change_resumesubmission': 'user.manage_hrbp_positions',
    'hrbp.add_jobposition': 'user.manage_hrbp_positions',
    'hrbp.change_jobposition': 'user.manage_hrbp_positions',
    'spider.view_acquisitiontask': 'user.view_spider_task',
    'spider.add_acquisitiontask': 'user.add_spider_task',
    'spider.change_acquisitiontask': 'user.change_spider_task',
}

# 合并映射：guard 专有 + LEGACY，构建双向快查表
_COMBINED_ALIASES: dict[str, str] = {**_GUARD_ALIASES}
for _legacy, _configured in LEGACY_ROLE_PERMISSIONS.items():
    _COMBINED_ALIASES.setdefault(_legacy, _configured)


@lru_cache(maxsize=512)
def permission_candidates(permission_code: str) -> tuple:
    """返回给定权限码的所有等价候选（含别名、LEGACY 映射双向展开）。"""
    if not permission_code or permission_code == '__authenticated__':
        return (permission_code,)

    candidates: list[str] = [permission_code]

    alias = _COMBINED_ALIASES.get(permission_code)
    if alias and alias not in candidates:
        candidates.append(alias)

    # LEGACY 双向查找
    for legacy, configured in LEGACY_ROLE_PERMISSIONS.items():
        if permission_code == configured and legacy not in candidates:
            candidates.append(legacy)
        elif permission_code == legacy and configured not in candidates:
            candidates.append(configured)

    if '.' in permission_code:
        _app_label, suffix = permission_code.split('.', 1)
        normalized = ''.join(ch for ch in suffix if ch.isalnum()).lower()
        try:
            from apps.user.config.permission_nodes import get_all_permission_codenames
            matching_codes = {
                code for code in get_all_permission_codenames()
                if ''.join(ch for ch in code if ch.isalnum()).lower() == normalized
            }
            if len(matching_codes) == 1:
                candidate = f'user.{next(iter(matching_codes))}'
                if candidate not in candidates:
                    candidates.append(candidate)
        except Exception:
            pass

    return tuple(dict.fromkeys(candidates))


def user_has_permission(user, permission_code: str) -> bool:
    """判断用户是否持有指定权限码（含候选展开）。"""
    if not getattr(user, 'is_authenticated', False):
        return False
    if getattr(user, 'is_superuser', False):
        return True
    has_perm = getattr(user, 'has_perm', lambda code: False)
    return any(bool(has_perm(c)) for c in permission_candidates(permission_code))
