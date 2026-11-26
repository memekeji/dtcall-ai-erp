from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('inventory', '0002_initial'),
    ]

    operations = [
        migrations.AddField(
            model_name='salesorderitem',
            name='batch_number',
            field=models.CharField(blank=True, max_length=50, verbose_name='指定出库批次'),
        ),
    ]
