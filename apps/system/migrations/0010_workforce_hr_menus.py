from django.db import migrations


def move_workforce_menus(apps, schema_editor, source, destination):
    Menu = apps.get_model('user', 'Menu')
    menus = Menu.objects.using(schema_editor.connection.alias)
    parent = menus.filter(pk=destination).first()
    if parent:
        menus.filter(pk__in=(12571, 12573, 12575, 12576), pid_id=source).update(
            pid_id=parent.pk, module_id=parent.module_id,
        )


def forward(apps, schema_editor):
    move_workforce_menus(apps, schema_editor, 1162, 1107)


def backward(apps, schema_editor):
    move_workforce_menus(apps, schema_editor, 1107, 1162)


class Migration(migrations.Migration):
    dependencies = [('system', '0009_schemaversion')]
    operations = [migrations.RunPython(forward, backward, atomic=True)]
