from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ('approval', '0008_approval_approval_business_record_uniq'),
        ('finance', '0015_invoice_id_indexes'),
    ]

    operations = [
        migrations.AddField(
            model_name='invoicerequest',
            name='approval',
            field=models.OneToOneField(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name='invoice_request_record',
                to='approval.approval',
                verbose_name='审批实例',
            ),
        ),
    ]
