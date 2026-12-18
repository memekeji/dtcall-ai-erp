from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("common", "0001_initial"),
    ]

    operations = [
        migrations.RemoveIndex(
            model_name="genericcustomfieldrecord",
            name="common_custom_target_idx",
        ),
        migrations.AlterField(
            model_name="genericcustomfielddefinition",
            name="key",
            field=models.CharField(max_length=48, verbose_name="字段标识"),
        ),
    ]
