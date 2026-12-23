from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ('approval', '0008_approval_approval_business_record_uniq'),
        ('oa', '0006_attendance_rule_flexible_hours'),
    ]

    operations = [
        migrations.AddField(
            model_name='approvalrequest',
            name='unified_approval',
            field=models.OneToOneField(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name='oa_request',
                to='approval.approval',
                verbose_name='统一审批关联',
            ),
        ),
    ]
