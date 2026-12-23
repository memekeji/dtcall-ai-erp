from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('user', '0007_employee_profile_draft_fields'),
    ]

    operations = [
        migrations.AddField(
            model_name='admin',
            name='login_fail_count',
            field=models.PositiveIntegerField(default=0, verbose_name='连续登录失败次数'),
        ),
        migrations.AddField(
            model_name='admin',
            name='login_locked_until',
            field=models.DateTimeField(null=True, blank=True, verbose_name='账号锁定截止时间'),
        ),
    ]
