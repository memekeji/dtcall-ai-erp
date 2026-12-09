from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('user', '0006_sync_project_comment_permissions')]
    operations = [
        migrations.AlterField(
            model_name='employeefile', name='id_card',
            field=models.CharField(max_length=18, unique=True, null=True, blank=True,
                                   default=None, verbose_name='身份证号')),
        migrations.AlterField(
            model_name='employeefile', name='birth_date',
            field=models.DateField(null=True, blank=True, verbose_name='出生日期')),
    ]
