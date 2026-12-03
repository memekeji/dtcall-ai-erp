"""Reconcile the older SQLite contact schema which recorded 0009 without its flag."""

from django.db import migrations
from django.db.models import Q
from django.db.models.functions import Trim


def repair_contact_channel(apps, schema_editor):
    connection = schema_editor.connection
    if connection.vendor != 'sqlite':
        return
    contact = apps.get_model('customer', 'Contact')
    table = contact._meta.db_table
    field = contact._meta.get_field('legacy_missing_channel')
    with connection.cursor() as cursor:
        columns = {column.name for column in connection.introspection.get_table_description(cursor, table)}
    if field.column in columns:
        return
    expected = {item.column for item in contact._meta.local_fields}
    if columns != expected - {field.column}:
        raise RuntimeError('存在未识别的客户联系人结构差异，未修改联系人表')

    # Add in place to preserve all existing columns, triggers and indexes.
    quote = schema_editor.quote_name
    phone, email = quote('phone'), quote('email')
    schema_editor.execute(
        f'ALTER TABLE {quote(table)} ADD COLUMN {quote(field.column)} bool NOT NULL DEFAULT 1 '
        f'CHECK ({quote(field.column)} OR length(trim(coalesce({phone}, \'\'))) > 0 '
        f'OR length(trim(coalesce({email}, \'\'))) > 0)'
    )
    contact.objects.using(connection.alias).annotate(
        clean_phone=Trim('phone'), clean_email=Trim('email'),
    ).filter(
        (Q(clean_phone__isnull=False) & ~Q(clean_phone=''))
        | (Q(clean_email__isnull=False) & ~Q(clean_email='')),
    ).update(legacy_missing_channel=False)


class Migration(migrations.Migration):
    dependencies = [('customer', '0013_credit_insurance_fulfillment')]
    operations = [migrations.RunPython(repair_contact_channel, migrations.RunPython.noop)]
