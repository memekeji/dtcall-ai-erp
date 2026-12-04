from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [('user', '0004_normalize_admin_legacy_timestamps')]

    # Schedule post_migrate permission seeding on existing installations, without changing business tables.
    operations = []
