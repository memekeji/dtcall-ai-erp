import logging

from django.db import migrations, models

logger = logging.getLogger(__name__)


def fix_negative_inventory(apps, schema_editor):
    Inventory = apps.get_model('inventory', 'Inventory')
    qs = Inventory.objects.filter(quantity__lt=0)
    count = qs.count()
    if count:
        logger.warning(
            '修复负库存记录: %d 条 quantity < 0 被重置为 0', count
        )
        qs.update(quantity=0)


class Migration(migrations.Migration):

    dependencies = [
        ('inventory', '0016_overduefulfillmentrequest'),
    ]

    operations = [
        migrations.RunPython(fix_negative_inventory, migrations.RunPython.noop),
        migrations.AddConstraint(
            model_name='inventory',
            constraint=models.CheckConstraint(
                check=models.Q(quantity__gte=0),
                name='inventory_quantity_nonneg',
            ),
        ),
    ]
