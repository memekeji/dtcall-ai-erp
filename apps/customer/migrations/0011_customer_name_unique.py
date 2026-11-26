from django.db import migrations, models


def _duplicate_customer_name(name, customer_id, used_names):
    """Return a deterministic unique name without discarding the duplicate row."""
    serial = 0
    while True:
        marker = f'（历史重复-{customer_id}'
        if serial:
            marker += f'-{serial}'
        marker += '）'
        candidate = f'{name[:255 - len(marker)].rstrip()}{marker}'
        if candidate not in used_names:
            return candidate
        serial += 1


def validate_customer_names_before_unique_index(apps, schema_editor):
    Customer = apps.get_model('customer', 'Customer')
    # Normalize legacy input noise before the index is created. Keep every
    # customer and its relations, but make historical duplicates distinguishable
    # instead of asking production operators to delete business data manually.
    rows = list(
        Customer.objects.values('id', 'name', 'delete_time').order_by('id')
    )
    grouped = {}
    for row in rows:
        normalized_name = (row['name'] or '').strip()
        if row['name'] != normalized_name:
            Customer.objects.filter(pk=row['id']).update(name=normalized_name)
        row['name'] = normalized_name
        grouped.setdefault(normalized_name, []).append(row)

    used_names = set(grouped)
    for name, customers in grouped.items():
        if len(customers) < 2:
            continue
        customers.sort(key=lambda row: (bool(row['delete_time']), row['id']))
        for duplicate in customers[1:]:
            replacement = _duplicate_customer_name(
                name, duplicate['id'], used_names
            )
            Customer.objects.filter(pk=duplicate['id']).update(name=replacement)
            used_names.add(replacement)


class Migration(migrations.Migration):
    dependencies = [
        ('customer', '0010_customerorder_order_type_and_supplier'),
    ]

    operations = [
        migrations.RunPython(
            validate_customer_names_before_unique_index,
            reverse_code=migrations.RunPython.noop,
        ),
        migrations.AlterField(
            model_name='customer',
            name='name',
            field=models.CharField(
                blank=True,
                default='',
                max_length=255,
                unique=True,
                verbose_name='客户名称',
            ),
        ),
        migrations.RemoveIndex(
            model_name='customer',
            name='idx_customer_name',
        ),
    ]
