from django.db import migrations, models
import django.db.models.deletion


def sync_existing_product_categories(apps, schema_editor):
    ProductCategory = apps.get_model('contract', 'ProductCategory')
    ProductCate = apps.get_model('contract', 'ProductCate')
    mapped_legacy_ids = set(
        ProductCategory.objects.exclude(legacy_cate_id__isnull=True).values_list(
            'legacy_cate_id', flat=True
        )
    )

    for category in ProductCategory.objects.order_by('id').iterator():
        legacy_category = None
        if category.legacy_cate_id:
            legacy_category = ProductCate.objects.filter(pk=category.legacy_cate_id).first()

        if legacy_category is None:
            legacy_category = (
                ProductCate.objects.exclude(pk__in=mapped_legacy_ids)
                .filter(title=category.name)
                .order_by('id')
                .first()
            )

        if legacy_category is None:
            legacy_category = ProductCate.objects.create(
                title=category.name,
                status=1 if category.is_active else 0,
            )
        else:
            legacy_category.title = category.name
            legacy_category.status = 1 if category.is_active else 0
            if category.is_active and legacy_category.delete_time is not None:
                legacy_category.delete_time = None
            legacy_category.save(
                update_fields=['title', 'status', 'delete_time', 'update_time']
            )

        ProductCategory.objects.filter(pk=category.pk).update(
            legacy_cate_id=legacy_category.pk
        )
        mapped_legacy_ids.add(legacy_category.pk)


def clear_legacy_category_links(apps, schema_editor):
    ProductCategory = apps.get_model('contract', 'ProductCategory')
    ProductCategory.objects.update(legacy_cate_id=None)


class Migration(migrations.Migration):

    dependencies = [
        ('contract', '0010_contract_approval_purchase_approval'),
    ]

    operations = [
        migrations.AddField(
            model_name='productcategory',
            name='legacy_cate',
            field=models.OneToOneField(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name='source_product_category',
                to='contract.productcate',
                verbose_name='关联旧产品分类',
            ),
        ),
        migrations.RunPython(
            sync_existing_product_categories,
            clear_legacy_category_links,
        ),
    ]
