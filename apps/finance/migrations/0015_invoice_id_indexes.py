from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('finance', '0014_finance_workflow_permissions'),
    ]

    operations = [
        migrations.AlterField(
            model_name='income',
            name='invoice_id',
            field=models.BigIntegerField(default=0, db_index=True, verbose_name='关联发票ID'),
        ),
        migrations.AlterField(
            model_name='invoiceverifyrecord',
            name='invoice_id',
            field=models.BigIntegerField(default=0, db_index=True, verbose_name='关联发票ID'),
        ),
        migrations.AlterField(
            model_name='invoicerequest',
            name='invoice_id',
            field=models.IntegerField(default=0, db_index=True, verbose_name='关联发票ID'),
        ),
        migrations.AlterField(
            model_name='accountsreceivable',
            name='invoice_id',
            field=models.BigIntegerField(default=0, db_index=True, verbose_name='发票ID'),
        ),
    ]
