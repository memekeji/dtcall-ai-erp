"""Shared record visibility for supply-chain pages and AI queries."""

from django.db.models import Q


def supply_chain_scope(user, queryset):
    if not getattr(user, 'is_authenticated', False):
        return queryset.none()
    if getattr(user, 'is_superuser', False):
        return queryset
    if user.has_perm('user.access_all_departments'):
        return queryset

    from apps.customer.crm.permissions import authorized_department_ids
    from apps.finance.access import finance_scope
    from apps.inventory.models import PurchaseOrder
    from apps.production.access import production_plan_scope

    fields = {
        value
        for field in queryset.model._meta.concrete_fields
        for value in (field.name, field.attname)
    }
    visible = Q(pk__in=[])
    for field_name in ('created_by_id', 'reviewer_id', 'engineer_id', 'requested_by_id'):
        if field_name in fields:
            visible |= Q(**{field_name: user.pk})
    if 'production_plan_id' in fields:
        visible |= Q(
            production_plan_id__in=production_plan_scope(user).values('pk'))
    if 'purchase_order_id' in fields:
        visible |= Q(
            purchase_order_id__in=finance_scope(
                user, PurchaseOrder.objects.all()).values('pk'))
    if queryset.model._meta.model_name == 'demandforecastplan':
        visible |= Q(
            source_type='production_plan',
            source_id__in=production_plan_scope(user).values('pk'),
        )
    if queryset.model._meta.model_name == 'prreviewtask':
        from apps.production.access import production_record_scope
        from apps.production.models import MaterialRequest

        visible |= Q(
            source_type='material_request',
            source_id__in=production_record_scope(user, MaterialRequest).values('pk'),
        )
    if 'forecast_plan_id' in fields:
        from .models import DemandForecastPlan

        visible |= Q(
            forecast_plan_id__in=supply_chain_scope(
                user, DemandForecastPlan.objects.all()).values('pk'))
    if 'forecast_result_id' in fields:
        from .models import DemandForecastPlan

        visible |= Q(
            forecast_result__forecast_plan_id__in=supply_chain_scope(
                user, DemandForecastPlan.objects.all()).values('pk'))
    if 'department_id' in fields:
        department_ids = authorized_department_ids(user)
        if department_ids:
            visible |= Q(department_id__in=department_ids)
    return queryset.filter(visible).distinct()
