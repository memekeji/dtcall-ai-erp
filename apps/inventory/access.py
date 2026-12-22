"""Shared visibility rules for warehouse-backed inventory records."""

from django.db.models import Q


def warehouse_scope(user, queryset=None):
    from .models import Warehouse

    queryset = Warehouse.objects.all() if queryset is None else queryset
    if not getattr(user, 'is_authenticated', False):
        return queryset.none()
    if getattr(user, 'is_superuser', False) or user.has_perm('user.access_all_departments'):
        return queryset

    from apps.system.middleware.data_permission_middleware import DataScopeFilter

    return DataScopeFilter.filter_by_data_owner(user, queryset, owner_field='manager_id')


def inventory_scope(user, queryset=None):
    from .models import Inventory

    queryset = Inventory.objects.all() if queryset is None else queryset
    if not getattr(user, 'is_authenticated', False):
        return queryset.none()
    return queryset.filter(warehouse_id__in=warehouse_scope(user).values('pk'))


def inventory_alert_scope(user, queryset=None):
    from .models import InventoryAlert

    queryset = InventoryAlert.objects.all() if queryset is None else queryset
    if not getattr(user, 'is_authenticated', False):
        return queryset.none()
    if getattr(user, 'is_superuser', False) or user.has_perm('user.access_all_departments'):
        return queryset
    return queryset.filter(
        Q(warehouse_id__in=warehouse_scope(user).values('pk')) |
        Q(handler_id=user.pk)
    ).distinct()
