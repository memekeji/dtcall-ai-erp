"""
双轨收敛：SalesOrder 新增 crm_order 可空外键，
并以确定性规则（订单编号相等）回填已存在的关联关系。
"""
import logging

from django.db import migrations, models
import django.db.models.deletion

logger = logging.getLogger(__name__)


def backfill_crm_order(apps, schema_editor):
    SalesOrder = apps.get_model('inventory', 'SalesOrder')
    CustomerOrder = apps.get_model('customer', 'CustomerOrder')

    # 建立 order_number → pk 映射（order_number 有唯一约束）
    crm_map = dict(
        CustomerOrder.objects.values_list('order_number', 'pk')
    )

    matched = 0
    skipped = 0

    for so in SalesOrder.objects.filter(crm_order__isnull=True).iterator():
        crm_pk = crm_map.get(so.code)
        if crm_pk is not None:
            so.crm_order_id = crm_pk
            so.save(update_fields=['crm_order_id'])
            matched += 1
        else:
            skipped += 1

    logger.info(
        '订单双轨回填完成: matched=%d skipped=%d', matched, skipped,
    )


class Migration(migrations.Migration):
    dependencies = [
        ('inventory', '0017_inventory_quantity_nonneg'),
        ('customer', '0015_customerinvoice_finance_invoice'),
    ]

    operations = [
        migrations.AddField(
            model_name='salesorder',
            name='crm_order',
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name='inventory_orders',
                to='customer.customerorder',
                verbose_name='CRM订单关联',
            ),
        ),
        migrations.RunPython(backfill_crm_order, migrations.RunPython.noop),
    ]
