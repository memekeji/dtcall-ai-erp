from django.core.exceptions import PermissionDenied


def parse_department_ids(raw):
    return [int(value) for value in map(str.strip, str(raw or '').split(','))
            if value.isascii() and value.isdecimal() and len(value) <= 10
            and 0 < int(value) <= 2147483647]


def visible_department_ids(user):
    if user.is_superuser or user.has_perm('user.access_all_departments'):
        return None

    department_ids = set()
    for value in (getattr(user, 'did', 0), getattr(user, 'auth_did', 0)):
        try:
            department_id = int(value or 0)
        except (TypeError, ValueError):
            continue
        if department_id > 0:
            department_ids.add(department_id)

    for attribute in ('auth_dids', 'son_dids'):
        department_ids.update(parse_department_ids(getattr(user, attribute, '')))

    return department_ids


def filter_employees_by_department(queryset, user):
    department_ids = visible_department_ids(user)
    if department_ids is None:
        return queryset
    return queryset.filter(did__in=department_ids)


def filter_departments_by_scope(queryset, user):
    department_ids = visible_department_ids(user)
    if department_ids is None:
        return queryset
    return queryset.filter(pk__in=department_ids)


def check_employee_management(operator, employee):
    if not can_manage_employee(operator, employee):
        raise PermissionDenied('不能管理权限超出本人范围的员工')


def can_manage_employee(operator, employee):
    if operator.is_superuser or employee.pk == operator.pk:
        return True
    if employee.is_superuser:
        return False
    from copy import copy
    account = copy(employee)
    account.status = 1
    if not account.get_all_permissions() <= operator.get_all_permissions():
        return False
    operator_ids = visible_department_ids(operator)
    account_ids = visible_department_ids(account)
    return operator_ids is None or (account_ids is not None and account_ids <= operator_ids)


def can_activate_department_roles(operator, department_id):
    if operator.is_superuser:
        return True
    from apps.user.models.permission import DepartmentGroup
    grants = DepartmentGroup.objects.filter(department_id=department_id).exclude(
        group__extension__status=False,
    ).values_list('group__permissions__content_type__app_label', 'group__permissions__codename')
    return all(not code or operator.has_perm(f'{app}.{code}') for app, code in grants)
