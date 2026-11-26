from django.conf import settings
from django.db.models import Q

from apps.customer.models import Customer


PRIVATE_DETAIL_PERMISSION = "user.view_customer_detail"
PUBLIC_DETAIL_PERMISSION = "user.view_public_customer_detail"
DETAIL_PERMISSIONS = (PRIVATE_DETAIL_PERMISSION, PUBLIC_DETAIL_PERMISSION)
PERMISSION_MIDDLEWARE = (
    "apps.system.middleware.permission_middleware.PermissionMiddleware"
)


def customer_visibility_q(user, *, require_detail_permission=False):
    user_id = getattr(user, "id", None)
    if not user_id:
        return Q(pk__in=[])
    shared = (
        Q(share_ids=str(user_id))
        | Q(share_ids__startswith=f"{user_id},")
        | Q(share_ids__endswith=f",{user_id}")
        | Q(share_ids__contains=f",{user_id},")
    )
    private = Q(belong_uid=user_id) | shared
    public = Q(belong_uid=0, discard_time=0)
    if (
        not require_detail_permission
        or PERMISSION_MIDDLEWARE not in settings.MIDDLEWARE
    ):
        return private | public

    visibility = Q(pk__in=[])
    if user.has_perm(PRIVATE_DETAIL_PERMISSION):
        visibility |= private
    if user.has_perm(PUBLIC_DETAIL_PERMISSION):
        visibility |= public
    return visibility


def visible_customer_queryset(
        user,
        queryset=None,
        *,
        require_detail_permission=False):
    queryset = queryset if queryset is not None else Customer.objects.all()
    if getattr(user, "is_superuser", False):
        return queryset
    return queryset.filter(
        customer_visibility_q(
            user,
            require_detail_permission=require_detail_permission,
        )
    )


def normalize_public_phone(value):
    return "".join(character for character in str(value or "") if character.isdigit())


def count_unique_public_contacts(rows):
    parents = {}

    def find(item):
        parents.setdefault(item, item)
        if parents[item] != item:
            parents[item] = find(parents[item])
        return parents[item]

    def union(left, right):
        left_root = find(left)
        right_root = find(right)
        if left_root != right_root:
            parents[right_root] = left_root

    isolated = 0
    for phone, email, name, position in rows:
        channels = []
        normalized_phone = normalize_public_phone(phone)
        normalized_email = str(email or "").strip().casefold()
        if normalized_phone:
            channels.append(("phone", normalized_phone))
        if normalized_email:
            channels.append(("email", normalized_email))
        if not channels:
            normalized_name = str(name or "").strip().casefold()
            normalized_position = str(position or "").strip().casefold()
            if normalized_name or normalized_position:
                channels.append(
                    ("person", normalized_name, normalized_position)
                )
        if not channels:
            isolated += 1
            continue
        for channel in channels:
            find(channel)
        for channel in channels[1:]:
            union(channels[0], channel)
    return len({find(item) for item in parents}) + isolated
