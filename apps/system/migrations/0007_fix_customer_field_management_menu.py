from django.db import migrations


def fix_customer_field_management_menu(apps, schema_editor):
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
        ('system', '0006_merge_crm_workbench_menu'),
    ]

    operations = [
        migrations.RunPython(fix_customer_field_management_menu, migrations.RunPython.noop),
    ]
