from __future__ import annotations

from django.contrib.auth.decorators import user_passes_test

_MANAGE_PERMISSIONS = ('user.change_config',)
_VIEW_PERMISSIONS = (*_MANAGE_PERMISSIONS, 'user.view_config')


def _can_access_update_center(user, permissions) -> bool:
    if not getattr(user, "is_authenticated", False):
        return False
    if getattr(user, "is_superuser", False):
        return True
    has_perm = getattr(user, "has_perm", None)
    if not callable(has_perm):
        return False
    return any(has_perm(permission) for permission in permissions)


def can_view_update_center(user) -> bool:
    return _can_access_update_center(user, _VIEW_PERMISSIONS)


def can_manage_update_center(user) -> bool:
    return _can_access_update_center(user, _MANAGE_PERMISSIONS)


def _update_access_required(permissions):
    def decorate(view):
        wrapped = user_passes_test(lambda user: _can_access_update_center(user, permissions))(view)
        wrapped.permission_required = permissions
        return wrapped
    return decorate


update_center_view_required = _update_access_required(_VIEW_PERMISSIONS)
update_center_manage_required = _update_access_required(_MANAGE_PERMISSIONS)
