from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('system', '0008_deploymentrecord'), ('customer', '0014_repair_legacy_contact_channel')]

    operations = [migrations.CreateModel(name='SchemaVersion', fields=[
        ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
        ('version', models.CharField(max_length=64)),
        ('updated_at', models.DateTimeField(auto_now=True)),
    ])]
