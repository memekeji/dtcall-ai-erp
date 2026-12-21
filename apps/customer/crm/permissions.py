"""Single source of truth for CRM object visibility.

Legacy customer sharing is stored as an untyped text column.  New code must
never use ``contains`` for it: user ``1`` must not inherit records shared to
user ``11``.
"""
import re

from django.db.models import Q

from apps.crm.models import CustomerTeamMember, Lead, Opportunity
from apps.customer.models import Customer, CustomerContract


_INTEGER_TOKEN = re.compile(r"^\d+$")


def exact_legacy_share_ids(value):
    """Return valid positive user IDs from the legacy comma/space list."""
    if not value:
        return set()
    result = set()
    for token in re.split(r"[\s,]+", str(value).strip()):
        if _INTEGER_TOKEN.fullmatch(token):
            number = int(token)
            if number > 0:
                result.add(number)
    return result


def _is_authenticated(user):
    return bool(user and getattr(user, "is_authenticated", False))


def _is_system_administrator(user):
    # `is_staff` is a legacy employee-type integer in this deployment, so it
    # must never be treated as an administrator grant.
    return _is_authenticated(user) and bool(getattr(user, "is_superuser", False))


def authorized_department_ids(user):
    """Read the existing Admin department-data grants without assumptions."""
    if not _is_authenticated(user):
        return set()
    if user.has_perm('user.access_all_departments'):
        from apps.department.models import Department

        return set(Department.objects.values_list('pk', flat=True))
    values = set()
    auth_did = getattr(user, "auth_did", 0)
    if isinstance(auth_did, int) and auth_did > 0:
        values.add(auth_did)
    for attribute in ("auth_dids", "son_dids"):
        values.update(exact_legacy_share_ids(getattr(user, attribute, "")))

    # Some legacy deployments expose this compatibility attribute instead of
    # `did`; it only contributes when it is a positive concrete department ID.
    for attribute in ("main_department_id",):
        value = getattr(user, attribute, 0)
        if isinstance(value, int) and value > 0:
            values.add(value)
    return values


def _legacy_share_q(user_id):
    # Django supplies REGEXP for SQLite tests and PostgreSQL supports the same
    # token-boundary expression. It accepts comma and whitespace separators.
    return Q(share_ids__regex=rf"(^|[,\s]){int(user_id)}($|[,\s])")


def customer_scope(user, queryset=None):
    """Return active customers visible to ``user`` under the CRM policy."""
    queryset = (Customer.objects.all() if queryset is None else queryset).filter(delete_time=0)
    if not _is_authenticated(user):
        return queryset.none()
    if _is_system_administrator(user):
        return queryset

    department_ids = authorized_department_ids(user)
    visibility = Q(belong_uid=user.id) | _legacy_share_q(user.id)
    visibility |= Q(
        crm_team_members__user_id=user.id,
        crm_team_members__deleted_at__isnull=True,
    )
    if department_ids:
        visibility |= Q(belong_did__in=department_ids)
    return queryset.filter(visibility).distinct()


def scoped_customer_queryset(user, queryset=None):
    """Compatibility alias for callers that need a reusable customer selector."""
    return customer_scope(user, queryset=queryset)


def get_scoped_customer(user, **lookup):
    """Get one active customer or raise ``Customer.DoesNotExist``."""
    return customer_scope(user).get(**lookup)


def can_access_customer(user, customer):
    if not customer or not getattr(customer, "pk", None):
        return False
    return customer_scope(user).filter(pk=customer.pk).exists()


def customer_contract_scope(user):
    return CustomerContract.objects.filter(delete_time=0, customer__in=customer_scope(user))


def lead_scope(user, queryset=None):
    queryset = (Lead.objects.all() if queryset is None else queryset).filter(deleted_at__isnull=True)
    if not _is_authenticated(user):
        return queryset.none()
    if _is_system_administrator(user):
        return queryset
    visibility = Q(owner_id=user.id)
    department_ids = authorized_department_ids(user)
    if department_ids:
        visibility |= Q(department_id__in=department_ids)
    return queryset.filter(visibility).distinct()


def opportunity_scope(user, queryset=None):
    queryset = (Opportunity.objects.all() if queryset is None else queryset).filter(deleted_at__isnull=True)
    if not _is_authenticated(user):
        return queryset.none()
    if _is_system_administrator(user):
        return queryset
    visibility = Q(owner_id=user.id) | Q(customer__in=customer_scope(user))
    department_ids = authorized_department_ids(user)
    if department_ids:
        visibility |= Q(department_id__in=department_ids)
    return queryset.filter(visibility).distinct()
