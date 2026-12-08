from django.db import migrations


def move_workforce_menus(apps, schema_editor, source, destination):
    tables = schema_editor.connection.introspection.table_names()
    # The historical app state may predate user.0002 even when its DDL is present.
    table_name = next((name for name in ('system_menu', 'mimu_menu') if name in tables), None)
    if table_name is None:
        return
    table = schema_editor.quote_name(table_name)
    with schema_editor.connection.cursor() as cursor:
        cursor.execute(f'SELECT module_id FROM {table} WHERE id = %s', [destination])
        parent = cursor.fetchone()
        if parent is not None:
            cursor.execute(
                f'UPDATE {table} SET pid_id = %s, module_id = %s '
                'WHERE pid_id = %s AND id IN (12571, 12573, 12575, 12576)',
                [destination, parent[0], source],
            )


def forward(apps, schema_editor):
    move_workforce_menus(apps, schema_editor, 1162, 1107)


def backward(apps, schema_editor):
    move_workforce_menus(apps, schema_editor, 1107, 1162)


class Migration(migrations.Migration):
    dependencies = [('system', '0009_schemaversion')]
    operations = [migrations.RunPython(forward, backward, atomic=True)]
