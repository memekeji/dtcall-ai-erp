from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('inventory', '0004_link_inventory_documents_to_order_items'),
    ]

    operations = [
        migrations.AlterField(
            model_name='stockcheck',
            name='status',
            field=models.IntegerField(
                choices=[
                    (1, '待盘点'),
                    (2, '盘点中'),
                    (3, '已完成'),
                    (4, '已取消'),
                    (5, '待审批'),
                ],
                default=1,
                verbose_name='状态',
            ),
        ),
    ]
