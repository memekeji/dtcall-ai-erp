from django.db import migrations


def consolidate_customer_field_menus(apps, schema_editor):
    Menu = apps.get_model('user', 'Menu')
    Menu.objects.filter(pk=1201).update(
        title='客户字段管理',
        src='/customer/field-management/',
        sort=79,
        status=1,
    )
    Menu.objects.filter(pk__in=(1202, 1203, 1204, 1205, 1206)).update(status=0)


class Migration(migrations.Migration):
    dependencies = [
        ('system', '0004_merge_service_and_backup'),
    ]

    operations = [
        migrations.RunPython(consolidate_customer_field_menus, migrations.RunPython.noop),
    ]
