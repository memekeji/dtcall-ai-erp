"""Shared permission checks for message API endpoints."""

from rest_framework.permissions import IsAuthenticated


class MessagePermission(IsAuthenticated):
    """Require the configured message permission after DRF authentication."""

    def has_permission(self, request, view):
        if not super().has_permission(request, view):
            return False

        user = request.user
        if getattr(user, 'status', 1) != 1:
            return False
        if getattr(user, 'is_superuser', False):
            return True

        action = getattr(view, 'action', None)
        required = getattr(view, 'message_permissions', {}).get(action) if action else None
        if required is None:
            required = getattr(view, 'required_permission', None)
        if required is None:
            required = getattr(self, 'required_permission', None)
        if required is None:
            return False

        if isinstance(required, (list, tuple, set)):
            return any(self._has_permission(user, permission) for permission in required)
        return self._has_permission(user, required)

    @staticmethod
    def _has_permission(user, permission):
        if '.' not in permission:
            permission = f'message.{permission}'
        return user.has_perm(permission)
