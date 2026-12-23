from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('contract', '0015_supplier_framework_contracts'),
    ]

    operations = [
        migrations.AlterField(
            model_name='contract',
            name='customer_id',
            field=models.IntegerField(default=0, db_index=True, verbose_name='关联客户ID'),
        ),
    ]
