from __future__ import annotations

from functools import wraps

from django.http import JsonResponse


def can_access_update_center(user) -> bool:
    return bool(user.is_authenticated and user.is_superuser)


def update_center_required(view):
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        if not can_access_update_center(request.user):
            return JsonResponse({'success': False, 'error': '仅超级管理员可以访问更新中心。'}, status=403)
        return view(request, *args, **kwargs)
    return wrapped
