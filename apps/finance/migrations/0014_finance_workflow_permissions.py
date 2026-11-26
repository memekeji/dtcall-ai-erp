from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [('finance', '0013_invoicerequest_delivery_note')]

    operations = [
        migrations.AlterModelOptions(
            name='expense',
            options={
                'ordering': ['-create_time'],
                'verbose_name': '报销申请',
                'verbose_name_plural': '报销申请',
                'permissions': [('submit_expense', '提交报销审批'), ('approve_expense', '审批报销')],
            },
        ),
        migrations.AlterModelOptions(
            name='financeaccount',
            options={
                'ordering': ['-create_time'],
                'verbose_name': '资金账户',
                'verbose_name_plural': '资金账户',
                'permissions': [('view_statistics', '查看财务统计')],
            },
        ),
    ]
