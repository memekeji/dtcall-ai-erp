from unittest.mock import patch

from django.core.management.base import CommandError
from django.db import OperationalError
from django.test import SimpleTestCase


@patch('apps.system.schema_startup.migration_lock')
@patch('apps.system.database_setup._schema_gaps', return_value=((), {}))
@patch('apps.system.schema_startup.repair_known_mysql_drift')
class SchemaStartupTests(SimpleTestCase):
    @patch('apps.system.schema_startup.SchemaVersion')
    @patch('apps.system.schema_startup.migration_state', return_value=('new', False, True))
    def test_check_only_never_locks_or_seeds(self, state, version, repair, gaps, lock):
        from apps.system.schema_startup import prepare_schema

        version.objects.filter.return_value.exists.return_value = True
        self.assertFalse(prepare_schema(apply=False))
        lock.assert_not_called()
        version.objects.update_or_create.assert_not_called()
        version.objects.filter.return_value.exists.return_value = False
        with self.assertRaisesMessage(CommandError, 'prepare_database'):
            prepare_schema(apply=False)

    @patch('apps.system.schema_startup.SchemaVersion')
    @patch('apps.system.schema_startup.migration_state', return_value=('current', False, True))
    def test_check_rejects_missing_columns_even_when_migration_history_is_current(
        self, state, version, repair, gaps, lock,
    ):
        from apps.system.schema_startup import prepare_schema

        gaps.return_value = ((), {'crm_customer': ('name',)})
        with self.assertRaisesMessage(CommandError, '缺少列'):
            prepare_schema(apply=False)
        version.objects.filter.assert_not_called()
        lock.assert_not_called()
        version.objects.update_or_create.assert_not_called()

    @patch('apps.system.schema_startup.time.sleep')
    @patch('apps.system.schema_startup.connection')
    @patch('apps.system.schema_startup.SchemaVersion')
    @patch('apps.system.schema_startup.call_command')
    @patch('apps.system.schema_startup.backup_schema')
    @patch('apps.system.schema_startup.migration_state')
    def test_temporary_mysql_error_reacquires_lock_and_rechecks_plan(
        self, state, backup, migrate, version, connection, sleep, repair, gaps, lock,
    ):
        from apps.system.schema_startup import prepare_schema

        connection.vendor = 'mysql'
        state.side_effect = [('new', True, True), ('new', True, True), ('new', False, True)]
        migrate.side_effect = [OperationalError(2013, 'lost connection'), None]
        self.assertTrue(prepare_schema())
        self.assertEqual(lock.call_count, 2)
        backup.assert_called_once()
        connection.close.assert_called_once()
        self.assertEqual(migrate.call_count, 2)
        version.objects.update_or_create.assert_called_once()

    @patch('apps.system.schema_startup.connection')
    @patch('apps.system.schema_startup.SchemaVersion')
    @patch('apps.system.schema_startup.call_command')
    @patch('apps.system.schema_startup.backup_schema')
    @patch('apps.system.schema_startup.migration_state')
    def test_existing_mysql_uses_adaptive_migration(self, state, backup, migrate, version, connection, *_):
        from apps.system.schema_startup import prepare_schema

        connection.vendor = 'mysql'
        state.side_effect = [('new', True, True), ('new', False, True)]
        self.assertTrue(prepare_schema())
        backup.assert_called_once()
        migrate.assert_called_once_with('migrate_idempotent', interactive=False)

    @patch('apps.system.schema_startup.SchemaVersion')
    @patch('apps.system.schema_startup.call_command')
    @patch('apps.system.schema_startup.backup_schema')
    @patch('apps.system.schema_startup.migration_state')
    def test_existing_database_is_backed_up_before_any_migration(self, state, backup, migrate, version, repair, *_):
        from apps.system.schema_startup import prepare_schema

        state.side_effect = [('new', True, True), ('new', False, True)]
        sequence = []
        backup.side_effect = lambda: sequence.append('backup')
        repair.side_effect = lambda: sequence.append('repair')
        migrate.side_effect = lambda *args, **kwargs: sequence.append(args[0])
        version.objects.update_or_create.side_effect = lambda **kwargs: sequence.append('version')
        self.assertTrue(prepare_schema())
        self.assertEqual(sequence, ['backup', 'repair', 'migrate', 'version'])
        self.assertFalse(migrate.call_args.kwargs.get('fake_initial', False))

    @patch('apps.system.schema_startup.SchemaVersion')
    @patch('apps.system.schema_startup.call_command')
    @patch('apps.system.schema_startup.backup_schema')
    @patch('apps.system.schema_startup.migration_state', return_value=('new', True, True))
    def test_backup_failure_blocks_schema_and_version_changes(self, state, backup, migrate, version, *_):
        from apps.system.schema_startup import prepare_schema

        backup.side_effect = OSError('no space')
        with self.assertRaises(OSError):
            prepare_schema()
        migrate.assert_not_called()
        version.objects.update_or_create.assert_not_called()

    @patch('apps.system.schema_startup.SchemaVersion')
    @patch('apps.system.schema_startup.call_command', side_effect=RuntimeError('DDL failed'))
    @patch('apps.system.schema_startup.backup_schema')
    @patch('apps.system.schema_startup.migration_state', return_value=('new', True, True))
    def test_migration_failure_never_marks_database_current(self, state, backup, migrate, version, *_):
        from apps.system.schema_startup import prepare_schema

        with self.assertRaisesRegex(RuntimeError, 'DDL failed'):
            prepare_schema()
        version.objects.update_or_create.assert_not_called()

    @patch('apps.system.schema_startup.SchemaVersion')
    @patch('apps.system.schema_startup.call_command')
    @patch('apps.system.schema_startup.backup_schema')
    @patch('apps.system.schema_startup.migration_state', return_value=('current', False, True))
    def test_current_database_does_not_dump_or_migrate_again(self, state, backup, migrate, version, *_):
        from apps.system.schema_startup import prepare_schema

        version.objects.filter.return_value.exists.return_value = True
        self.assertFalse(prepare_schema())
        backup.assert_not_called()
        migrate.assert_not_called()
        version.objects.update_or_create.assert_not_called()

    @patch('apps.system.schema_startup.SchemaVersion')
    @patch('apps.system.schema_startup.call_command')
    @patch('apps.system.schema_startup.backup_schema')
    @patch('apps.system.schema_startup.migration_state', return_value=('new', True, True))
    def test_disabled_automation_still_blocks_outdated_schema(self, state, backup, migrate, version, *_):
        from apps.system.schema_startup import prepare_schema

        with self.assertRaisesMessage(CommandError, 'prepare_database'):
            prepare_schema(apply=False)
        backup.assert_not_called()
        migrate.assert_not_called()
        version.objects.update_or_create.assert_not_called()
