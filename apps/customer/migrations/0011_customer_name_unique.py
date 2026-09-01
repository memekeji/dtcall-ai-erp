from django.db import migrations, models


def validate_customer_names_before_unique_index(apps, schema_editor):
    Customer = apps.get_model('customer', 'Customer')
    # Normalize legacy input noise before the index is created. The migration
    # aborts transactionally if normalization would collapse two customers.
    for customer in Customer.objects.exclude(name='').iterator():
        normalized_name = (customer.name or '').strip()
        if customer.name != normalized_name:
            Customer.objects.filter(pk=customer.pk).update(name=normalized_name)

    duplicates = list(
        Customer.objects.values('name')
        .annotate(total=models.Count('id'))
        .filter(total__gt=1)
        .values_list('name', flat=True)[:10]
    )
    if duplicates:
        names = '、'.join(str(name) for name in duplicates)
        raise RuntimeError(
            '客户名称存在重复，无法启用唯一约束。请先合并或删除重复客户：'
            f'{names}'
        )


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
