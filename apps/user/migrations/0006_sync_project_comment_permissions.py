from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [('user', '0005_sync_personal_permission_catalog')]
    # The existing post_migrate seeder adds new grants without restoring revoked ones.
    operations = []
