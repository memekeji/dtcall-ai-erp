from rest_framework.permissions import IsAuthenticated


class RoleActionPermission(IsAuthenticated):
    """Use the same configurable grants as the web pages."""

    def has_permission(self, request, view):
        if not super().has_permission(request, view) or request.user.status != 1:
            return False
        action = {'GET': 'view', 'HEAD': 'view', 'OPTIONS': 'view', 'POST': 'add',
                  'PATCH': 'change', 'PUT': 'change', 'DELETE': 'delete'}.get(request.method)
        if action is None:
            return False
        code = getattr(view, 'role_actions', {}).get(action, f'{action}_{view.role_resource}')
        return request.user.has_perm(f'user.{code}')
