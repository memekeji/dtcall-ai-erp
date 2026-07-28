import csv
import io

from django.core.exceptions import PermissionDenied, ValidationError

from apps.crm.models import DataExportAudit
from apps.customer.crm.permissions import customer_scope


EXPORT_FIELDS = (
    'customer_name', 'province', 'city', 'address', 'contact_name', 'contact_phone',
    'contact_email', 'tax_num', 'tax_mobile', 'bank_account',
)


def mask_phone(value):
    value = str(value or '')
    if len(value) <= 7:
        return '*' * len(value)
    return f'{value[:3]}****{value[-4:]}'


def mask_email(value):
    value = str(value or '')
    if '@' not in value:
        return '*' * len(value)
    local, domain = value.split('@', 1)
    if len(local) <= 2:
        masked_local = f'{local[:1]}***'
    else:
        masked_local = f'{local[:1]}***{local[-1:]}'
    return f'{masked_local}@{domain}'


def mask_identifier(value):
    value = str(value or '')
    if len(value) <= 8:
        return '*' * len(value)
    return f'{value[:4]}{"*" * (len(value) - 8)}{value[-4:]}'


def can_reveal_sensitive(user):
    return bool(
        getattr(user, 'is_superuser', False)
        or (getattr(user, 'is_authenticated', False) and user.has_perm('crm.export_sensitive_customer'))
    )


def serialize_customer_export_row(customer, *, reveal_sensitive=False):
    contact = customer.contacts.filter(is_primary=True).first() or customer.contacts.first()
    row = {
        'customer_name': customer.name,
        'province': customer.province,
        'city': customer.city,
        'address': customer.address,
        'contact_name': contact.contact_person if contact else '',
        'contact_phone': contact.phone if contact else '',
        'contact_email': contact.email if contact else '',
        'tax_num': customer.tax_num,
        'tax_mobile': customer.tax_mobile,
        'bank_account': customer.tax_banksn,
    }
    if not reveal_sensitive:
        row.update({
            'contact_phone': mask_phone(row['contact_phone']),
            'contact_email': mask_email(row['contact_email']),
            'tax_num': mask_identifier(row['tax_num']),
            'tax_mobile': mask_phone(row['tax_mobile']),
            'bank_account': mask_identifier(row['bank_account']),
        })
    return row


def export_customers_csv(*, user, purpose, reveal_sensitive=False, request_id=''):
    purpose = str(purpose or '').strip()
    if not purpose:
        raise ValidationError('导出用途不能为空')
    if reveal_sensitive and not can_reveal_sensitive(user):
        raise PermissionDenied('无权导出客户敏感字段')

    queryset = customer_scope(user).prefetch_related('contacts').order_by('id')
    output = io.StringIO(newline='')
    writer = csv.DictWriter(output, fieldnames=EXPORT_FIELDS)
    writer.writeheader()
    row_count = 0
    for customer in queryset:
        writer.writerow(
            serialize_customer_export_row(customer, reveal_sensitive=reveal_sensitive)
        )
        row_count += 1
    audit = DataExportAudit.objects.create(
        user=user,
        resource='customer',
        purpose=purpose,
        filter_summary={
            'scope': 'customer_scope',
            'fields': list(EXPORT_FIELDS),
        },
        row_count=row_count,
        masked=not reveal_sensitive,
        sensitivity='sensitive' if reveal_sensitive else 'standard',
        request_id=str(request_id or '')[:100],
    )
    return output.getvalue(), audit

