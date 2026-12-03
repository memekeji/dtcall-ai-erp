from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('system', '0007_fix_customer_field_management_menu')]

    operations = [migrations.CreateModel(name='DeploymentRecord', fields=[
        ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
        ('state', models.TextField()),
    ])]
