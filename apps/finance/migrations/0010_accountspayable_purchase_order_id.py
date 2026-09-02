from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("finance", "0009_income_order_id_and_finance_order_indexes"),
    ]

    operations = [
        migrations.AddField(
            model_name="accountspayable",
            name="purchase_order_id",
            field=models.BigIntegerField(
                db_index=True, default=0, verbose_name="关联库存采购单ID"
            ),
        ),
    ]
