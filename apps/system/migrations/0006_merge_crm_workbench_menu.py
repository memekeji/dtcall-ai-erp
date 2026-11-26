from django.db import migrations


def merge_crm_workbench_menu(apps, schema_editor):
    Menu = apps.get_model('user', 'Menu')
    Menu.objects.filter(pk=12530).update(
        title='销售工作台',
        src='/customer/crm/workbench/',
        sort=69,
        status=1,
    )
    Menu.objects.filter(pk=12535).update(status=0)


class Migration(migrations.Migration):
    dependencies = [
        ('system', '0005_consolidate_customer_field_menus'),
    ]

    operations = [
        migrations.RunPython(merge_crm_workbench_menu, migrations.RunPython.noop),
    ]
