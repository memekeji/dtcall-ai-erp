from dataclasses import dataclass
from functools import lru_cache

from django.db.models import Q

from apps.system.middleware.data_permission_middleware import PermissionChecker


def build_csv_membership_q(field_name: str, value) -> Q:
    normalized = str(value or '').strip()
    if not normalized:
        return Q(pk__in=[])
    return (
        Q(**{field_name: normalized}) |
        Q(**{f'{field_name}__startswith': f'{normalized},'}) |
        Q(**{f'{field_name}__endswith': f',{normalized}'}) |
        Q(**{f'{field_name}__contains': f',{normalized},'})
    )


@dataclass(slots=True)
class PermissionCheckResult:
    allowed: bool
    reason: str


@lru_cache(maxsize=512)
def permission_candidates(permission_code: str) -> tuple[str, ...]:
    """Return model and role-editor spellings of one permission."""
    if not permission_code or permission_code == '__authenticated__':
        return (permission_code,)
    aliases = {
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
        'finance.view_expense': 'user.view_reimbursement',
        'finance.add_expense': 'user.add_reimbursement',
        'finance.change_expense': 'user.change_reimbursement',
        'finance.delete_expense': 'user.delete_reimbursement',
        'finance.approve_expense': 'user.approve_reimbursement',
        'finance.view_income': 'user.view_payment_receive',
        'finance.add_income': 'user.add_payment_receive',
        'finance.change_income': 'user.change_payment_receive',
        'finance.view_payment': 'user.view_payment',
        'finance.view_invoice': 'user.view_invoice',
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
    candidates = [permission_code]
    alias = aliases.get(permission_code)
    if alias:
        candidates.append(alias)

    app_label, suffix = permission_code.split('.', 1)
    normalized = ''.join(char for char in suffix if char.isalnum()).lower()
    try:
        from apps.user.config.permission_nodes import get_all_permission_codenames

        matching_codes = {
            code for code in get_all_permission_codenames()
            if ''.join(char for char in code if char.isalnum()).lower() == normalized
        }
        if len(matching_codes) == 1:
            candidates.append(f'user.{next(iter(matching_codes))}')
    except Exception:
        pass
    return tuple(dict.fromkeys(candidates))


def user_has_permission(user, permission_code: str) -> bool:
    if not getattr(user, 'is_authenticated', False):
        return False
    if getattr(user, 'is_superuser', False):
        return True
    has_perm = getattr(user, 'has_perm', lambda code: False)
    return any(bool(has_perm(candidate)) for candidate in permission_candidates(permission_code))


class AIPermissionGuard:
    OPERATION_TO_CHECKER = {
        'query': 'can_view',
        'list': 'can_view',
        'detail': 'can_view',
        'create': 'can_add',
        'update': 'can_change',
        'delete': 'can_delete',
        'approve': 'can_approve',
    }

    RESOURCE_PERMISSION_ALIASES = {
        'finance': 'reimbursement',
        'invoice_request': 'invoice',
    }

    def check_action_permission(
            self,
            user,
            action,
            permission_code: str,
            queryset=None,
            exact_permission: bool = False):
        if not getattr(user, 'is_authenticated', False):
            return PermissionCheckResult(allowed=False, reason='unauthenticated')

        checker_name = self.OPERATION_TO_CHECKER.get(action.operation, 'can_operate')
        checker = getattr(PermissionChecker, checker_name)
        permission_name = permission_code.split('.', 1)[-1] if '.' in permission_code else permission_code
        app_label = permission_code.split('.', 1)[0] if '.' in permission_code else 'user'
        resource_type = permission_name.split('_', 1)[-1] if '_' in permission_name else permission_name
        resource_type = self.RESOURCE_PERMISSION_ALIASES.get(resource_type, resource_type)

        if exact_permission or checker_name == 'can_operate':
            allowed = self._check_exact_permission(user, permission_code)
        elif app_label != 'user':
            allowed = self._check_exact_permission(user, permission_code)
        else:
            allowed = checker(user, resource_type)

        if not allowed:
            return PermissionCheckResult(allowed=False, reason='missing_permission')

        if queryset is not None and hasattr(queryset, 'exists') and not queryset.exists():
            return PermissionCheckResult(allowed=False, reason='out_of_scope')

        return PermissionCheckResult(allowed=True, reason='allowed')

    def _check_exact_permission(self, user, permission_code: str) -> bool:
        return user_has_permission(user, permission_code)
