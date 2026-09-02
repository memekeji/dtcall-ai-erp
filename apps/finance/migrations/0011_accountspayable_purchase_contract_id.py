from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("finance", "0010_accountspayable_purchase_order_id"),
    ]

    operations = [
        migrations.AddField(
            model_name="accountspayable",
            name="purchase_contract_id",
            field=models.BigIntegerField(
                db_index=True, default=0, verbose_name="关联采购合同ID"
            ),
        ),
    ]
