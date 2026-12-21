from django.db.models import Q
from django.contrib.auth import get_user_model
from django.db.models.query import QuerySet
from django.shortcuts import get_object_or_404

from apps.customer.crm.permissions import authorized_department_ids
from .models import BOM, ProcessRoute, ProductionPlan, ProductionTask


def production_plan_scope(user, *, write=False, queryset=None):
    plans = ProductionPlan.objects.all() if queryset is None else queryset
    if not user.is_authenticated:
        return plans.none()
    if user.is_superuser:
        return plans
    scope = Q(creator_id=user.pk) | Q(manager_id=user.pk)
    if not write:
        scope |= Q(department_id__in=authorized_department_ids(user))
    return plans.filter(scope)


def production_task_scope(user, *, write=False, queryset=None):
    tasks = ProductionTask.objects.all() if queryset is None else queryset
    if not user.is_authenticated:
        return tasks.none()
    if user.is_superuser:
        return tasks
    return tasks.filter(
        Q(creator_id=user.pk) | Q(assignee_id=user.pk) |
        Q(plan_id__in=production_plan_scope(user, write=write).values('pk'))
    )


def created_production_scope(user, model):
    queryset = model.objects.all()
    if not user.is_authenticated:
        return queryset.none()
    if user.is_superuser:
        return queryset
    return queryset.filter(creator_id=user.pk)


def production_bom_scope(user):
    return created_production_scope(user, BOM)


def production_route_scope(user):
    return created_production_scope(user, ProcessRoute)


_PARENT_FIELDS = {
    'proceduresetitem': ('procedure_set', 'procedure'),
    'processrouteitem': ('process_route', 'procedure'),
    'bomitem': ('bom',),
    'qualitycheck': ('task',),
    'datacollection': ('task', 'equipment'),
    'productiondatapoint': ('task', 'equipment', 'data_source', 'collection'),
    'sop': ('procedure',),
    'datamapping': ('data_source',),
    'datacollectionrecord': ('data_source',),
    'productionorderchange': ('production_plan',),
    'productionlinedayplan': ('production_plan',),
    'materialrequestitem': ('material_request', 'bom_item'),
    'materialissue': ('material_request', 'production_plan'),
    'materialissueitem': ('material_issue', 'material_request_item'),
    'materialreturn': ('material_issue', 'production_plan'),
    'materialreturnitem': ('material_return', 'material_issue_item'),
    'workcompletionreport': ('production_task',),
    'workcompletionredflush': ('completion_report',),
    'productreceipt': ('completion_report', 'production_plan'),
    'materialscrap': ('material_issue', 'production_plan'),
    'materialscrapitem': ('material_scrap', 'material_issue_item'),
    'ordermaterialconfirmation': ('production_plan', 'material_issue'),
    'resourceconsumption': ('production_task',),
}
_OWNER_FIELDS = {
    'creator', 'created_by', 'owner', 'manager', 'assignee', 'responsible_person',
    'confirmed_by', 'approved_by',
}


def production_record_scope(user, model, queryset=None, *, depth=4):
    queryset = model._default_manager.all() if queryset is None else queryset
    if not user.is_authenticated:
        return queryset.none()
    if user.is_superuser:
        return queryset
    if model is ProductionPlan:
        return production_plan_scope(user, queryset=queryset)
    if model is ProductionTask:
        return production_task_scope(user, queryset=queryset)
    if model is BOM:
        return production_bom_scope(user).filter(pk__in=queryset.values('pk'))
    if model is ProcessRoute:
        return production_route_scope(user).filter(pk__in=queryset.values('pk'))

    scope = Q(pk__in=[])
    departments = authorized_department_ids(user)
    fields = {field.name: field for field in model._meta.concrete_fields}
    for name in _OWNER_FIELDS:
        field = fields.get(name)
        if field and field.is_relation and field.remote_field.model is get_user_model():
            scope |= Q(**{field.attname: user.pk})
    if 'department_id' in {field.attname for field in fields.values()} and departments:
        scope |= Q(department_id__in=departments)
    elif 'department' in fields and departments:
        scope |= Q(department_id__in=departments)
    if 'did' in fields and departments:
        scope |= Q(did__in=departments)

    if depth > 0:
        for name in _PARENT_FIELDS.get(model._meta.model_name, ()):
            field = fields.get(name)
            if not field or not field.is_relation:
                continue
            parent_scope = production_record_scope(
                user, field.remote_field.model, depth=depth - 1,
            )
            scope |= Q(**{f'{field.attname}__in': parent_scope.values('pk')})
    return queryset.filter(scope).distinct()


def production_object_or_404(user, model_or_queryset, **lookup):
    source = model_or_queryset
    model = source.model if isinstance(source, QuerySet) else source
    queryset = source if isinstance(source, QuerySet) else model._default_manager.all()
    return get_object_or_404(production_record_scope(user, model, queryset), **lookup)
