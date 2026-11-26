from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [('ai', '0010_add_ai_operation_cancelled_status')]

    operations = [
        migrations.AddField(
            model_name='aitask',
            name='cancel_requested',
            field=models.BooleanField(default=False, verbose_name='请求取消'),
        ),
        migrations.AddField(
            model_name='aitask',
            name='parent_task',
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name='retry_tasks',
                to='ai.aitask',
                verbose_name='重试来源',
            ),
        ),
        migrations.AddField(
            model_name='aitask',
            name='retry_count',
            field=models.PositiveIntegerField(default=0, verbose_name='重试次数'),
        ),
        migrations.AlterField(
            model_name='aitask',
            name='status',
            field=models.CharField(
                choices=[
                    ('pending', '待执行'),
                    ('running', '执行中'),
                    ('completed', '已完成'),
                    ('failed', '执行失败'),
                    ('cancelled', '已取消'),
                ],
                default='pending',
                max_length=20,
                verbose_name='状态',
            ),
        ),
        migrations.AddField(
            model_name='aiworkflowexecution',
            name='cancel_requested',
            field=models.BooleanField(default=False, verbose_name='请求取消'),
        ),
        migrations.AddField(
            model_name='aiworkflowexecution',
            name='parent_execution',
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name='retry_executions',
                to='ai.aiworkflowexecution',
                verbose_name='重试来源',
            ),
        ),
        migrations.AddField(
            model_name='aiworkflowexecution',
            name='retry_count',
            field=models.PositiveIntegerField(default=0, verbose_name='重试次数'),
        ),
    ]
