from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('inventory', '0003_sales_order_item_batch_number'),
    ]

    operations = [
        migrations.AddField(
            model_name='stockinitem',
            name='purchase_order_item',
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=models.deletion.SET_NULL,
                related_name='stock_in_items',
                to='inventory.purchaseorderitem',
                verbose_name='采购订单明细',
            ),
        ),
        migrations.AddField(
            model_name='stockoutitem',
            name='sales_order_item',
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=models.deletion.SET_NULL,
                related_name='stock_out_items',
                to='inventory.salesorderitem',
                verbose_name='销售订单明细',
            ),
        ),
    ]
