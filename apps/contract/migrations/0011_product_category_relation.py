from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ('contract', '0010_contract_approval_purchase_approval'),
    ]

    operations = [
        migrations.AddField(
            model_name='product',
            name='category',
            field=models.ForeignKey(
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name='products',
                to='contract.productcategory',
                verbose_name='产品分类',
            ),
        ),
        migrations.RemoveField(
            model_name='product',
            name='cate',
        ),
    ]
