from datetime import datetime, time
from zoneinfo import ZoneInfo

from django.db import migrations


LOCAL_TIME_ZONE = ZoneInfo('Asia/Shanghai')
DATE_FIELDS = ('birthday', 'work_date', 'graduate_day', 'entry_time')
TIMESTAMP_FIELDS = ('create_time', 'update_time', 'last_login_time')


def normalize_value(value):
    if not value:
        return 0

    try:
        raw_value = str(int(value))
    except (TypeError, ValueError):
        return value

    if len(raw_value) == 8:
        try:
            parsed_date = datetime.strptime(raw_value, '%Y%m%d').date()
        except ValueError:
            return int(raw_value)
        return int(datetime.combine(
            parsed_date,
            time.min,
            tzinfo=LOCAL_TIME_ZONE,
        ).timestamp())
    if len(raw_value) == 13:
        return int(raw_value) // 1000
    return int(raw_value)


def normalize_admin_timestamps(apps, schema_editor):
    Admin = apps.get_model('user', 'Admin')
    fields = (*DATE_FIELDS, *TIMESTAMP_FIELDS)
    for admin in Admin.objects.only('id', *fields).iterator(chunk_size=500):
        changed_fields = []
        for field_name in fields:
            current_value = getattr(admin, field_name)
            normalized_value = normalize_value(current_value)
            if current_value != normalized_value:
                changed_fields.append((field_name, normalized_value))
        if changed_fields:
            Admin.objects.filter(pk=admin.pk).update(**dict(changed_fields))


class Migration(migrations.Migration):
    dependencies = [
        ('user', '0003_usermenupreference'),
    ]

    operations = [
        migrations.RunPython(normalize_admin_timestamps, migrations.RunPython.noop),
    ]
