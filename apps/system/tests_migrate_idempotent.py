from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock, call, patch

from django.db.backends.ddl_references import Columns, Statement, Table
from django.db.backends.mysql.schema import DatabaseSchemaEditor
from django.db import models
from django.db.migrations import Migration, RunPython
from django.test import SimpleTestCase

from apps.system.migration_recovery import MigrationRecoveryError, RecoverySchemaEditor, recovery_schema_editor


class MigrationRecoveryTests(SimpleTestCase):
    def test_data_migrations_use_checkpoint_without_changing_original_operation(self):
        from apps.system.migration_checkpoint import CheckpointedMigrate

        migrate = CheckpointedMigrate(self.connection)
        migrate.verbosity = 0
        migration = Migration('0001_arbitrary', 'future_app')
        operation = RunPython(RunPython.noop, atomic=True)
        migration.operations = [operation]
        with patch.object(migrate, '_validate_receipts'), patch.object(migrate, 'run_checkpointed') as run:
            migrate.migration_progress_callback('apply_start', migration)
            migration.operations[0].database_forwards('future_app', self.editor, None, None)
            run.assert_called_once()
        self.assertTrue(operation.atomic)
        self.assertFalse(migration.operations[0].atomic)

    def test_unknown_checkpoint_stops_before_any_migration_operation(self):
        from apps.system.migration_checkpoint import CheckpointedMigrate

        migrate = CheckpointedMigrate(self.connection)
        migrate.verbosity = 0
        migration = Migration('0001_arbitrary', 'future_app')
        operation = RunPython(RunPython.noop)
        migration.operations = [operation]
        for receipt, message in [((0, 'different', 1), 'definition changed'), ((0, 'different', 0), 'Cannot prove')]:
            with patch.object(migrate, '_ensure_journal'), patch.object(migrate, '_query', return_value=receipt):
                with self.assertRaisesMessage(MigrationRecoveryError, message):
                    migrate.migration_progress_callback('apply_start', migration)
            self.assertIs(migration.operations[0], operation)

    def setUp(self):
        self.connection = MagicMock(mysql_is_mariadb=False)
        self.editor = RecoverySchemaEditor(self.connection, atomic=False)
        self.editor.target_fields = {}
        self.cursor = self.connection.cursor.return_value.__enter__.return_value

    def test_future_nonnull_json_column_can_wait_for_its_add_field(self):
        field = models.JSONField(default=dict)
        field.set_attributes_from_name('summary')
        self.connection.data_types = {'JSONField': 'json'}
        row = ('summary', 'json', None, 'YES', '', "json_object()", 'DEFAULT_GENERATED')
        self.editor._verify_column('sample', field, row, {}, pending_add=True)
        self.connection.cursor.assert_not_called()
        with self.assertRaisesMessage(MigrationRecoveryError, 'sample.summary'):
            self.editor._verify_column('sample', field, row[:1] + ('longtext',) + row[2:], {}, pending_add=True)

    def test_decimal_type_alias_allows_recovery_but_not_precision_change(self):
        field = models.DecimalField(max_digits=15, decimal_places=2, default=Decimal('0.00'))
        field.set_attributes_from_name('subtotal')
        self.connection.data_types = {'DecimalField': 'numeric(%(max_digits)s, %(decimal_places)s)'}
        row = ('subtotal', 'decimal(15,2)', None, 'NO', '', '0.00', '')
        self.editor._verify_column('sample', field, row, {}, pending_add=True)
        for column_type, extra in [('decimal(15,3)', ''), ('decimal(15,2) unsigned', ''),
                                   ('decimal(15,2)', 'STORED GENERATED')]:
            with self.assertRaisesMessage(MigrationRecoveryError, 'sample.subtotal'):
                self.editor._verify_column('sample', field, row[:1] + (column_type,) + row[2:6] + (extra,), {}, pending_add=True)

    def test_finishing_interrupted_add_only_backfills_null_rows(self):
        self.connection.ops.quote_name.side_effect = lambda name: f'`{name}`'
        field = models.JSONField(default=dict)
        field.set_attributes_from_name('summary')
        model = SimpleNamespace(_meta=SimpleNamespace(db_table='sample'))
        row = ('summary', 'json', None, 'YES', '', 'json_object()', 'DEFAULT_GENERATED', '', '')
        with patch.object(self.editor, 'execute') as execute, \
                patch.object(self.editor, 'column_sql', return_value=('json NOT NULL', [])), \
                patch.object(self.editor, 'effective_default', return_value='{}'):
            self.connection.sql_mode = set()
            with self.assertRaisesMessage(MigrationRecoveryError, 'Strict SQL mode'):
                self.editor._finish_added_column(model, field, row)
            execute.assert_not_called()
            self.connection.sql_mode = {'STRICT_TRANS_TABLES'}
            self.editor._finish_added_column(model, field, row)
            self.assertEqual(execute.call_args_list, [
                call('UPDATE `sample` SET `summary` = %s WHERE `summary` IS NULL', ['{}']),
                call('ALTER TABLE `sample` MODIFY COLUMN `summary` json NOT NULL', None),
            ])

    @patch.object(DatabaseSchemaEditor, 'execute')
    def test_index_is_reused_only_when_its_definition_matches(self, execute):
        parts = ['table', 'non_unique', 'key_name', 'seq_in_index', 'column_name', 'collation',
                 'cardinality', 'sub_part', 'packed', 'null', 'index_type', 'visible']
        self.cursor.description = [(name,) for name in parts]
        row = ('sample', 1, 'sample_index', 1, 'value', 'A', 0, None, None, 'YES', 'BTREE', 'YES')
        index = Statement(self.editor.sql_create_index, table=Table('sample', self.editor.quote_name),
                          name='`sample_index`', columns=Columns('sample', ['value'], self.editor.quote_name),
                          extra='')
        self.cursor.fetchall.return_value = [row]
        self.editor.execute(index)
        execute.assert_not_called()
        self.cursor.fetchall.return_value = [row[:-1] + ('NO',)]
        with self.assertRaisesMessage(MigrationRecoveryError, 'sample.sample_index'):
            self.editor.execute(index)
        self.cursor.fetchall.return_value = []
        self.editor.execute(index)
        execute.assert_called_once_with(index, ())

    @patch.object(DatabaseSchemaEditor, 'execute')
    def test_raw_operations_are_not_intercepted(self, execute):
        self.editor.execute('UPDATE sample SET value=value+1')
        self.connection.cursor.assert_not_called()
        execute.assert_called_once_with('UPDATE sample SET value=value+1', ())

    @patch.object(DatabaseSchemaEditor, 'execute')
    def test_existing_check_must_be_enforced_and_equivalent(self, execute):
        sql = Statement(self.editor.sql_create_check, table=Table('sample', self.editor.quote_name),
                        name='`positive_value`', check='`value` >= 0')
        self.cursor.fetchall.return_value = [('((`value` >= 0))', 'YES')]
        self.editor.execute(sql)
        with patch.object(self.editor, '_canonical_check_matches', return_value=False) as canonical:
            for row in [('(`value` >= 0)', 'NO'), ('(`value` > 0)', 'YES')]:
                self.cursor.fetchall.return_value = [row]
                with self.assertRaisesMessage(MigrationRecoveryError, 'sample.positive_value'):
                    self.editor.execute(sql)
            canonical.assert_called_once_with('sample', 'positive_value', '`value` >= 0')
        execute.assert_not_called()

    def test_existing_check_uses_database_canonical_form(self):
        self.connection.in_atomic_block = False
        with patch.object(self.editor, 'quote_name', side_effect=lambda name: f'`{name}`'):
            self.cursor.fetchone.side_effect = [
                ('sample', "CREATE TABLE `sample` (`kind` varchar(20), CONSTRAINT `kind_valid` CHECK ((`kind` in (_utf8mb4'a',_utf8mb4'b'))))"),
                ('probe', "CREATE TEMPORARY TABLE `probe` (`kind` varchar(20), CONSTRAINT `dtcall_check_expected` CHECK ((`kind` in (_utf8mb4'a',_utf8mb4'b'))))"),
            ]
            self.assertTrue(self.editor._canonical_check_matches('sample', 'kind_valid', "`kind` IN ('a', 'b')"))
        commands = [args[0] for args, kwargs in self.cursor.execute.call_args_list]
        self.assertTrue(commands[1].startswith('CREATE TEMPORARY TABLE '))
        self.assertTrue(commands[-1].startswith('DROP TEMPORARY TABLE '))
        self.assertNotIn('ALTER TABLE `sample`', '\n'.join(commands))

    def test_wider_column_must_match_later_schema(self):
        def field(width):
            return SimpleNamespace(column='value', null=False, primary_key=False, unique=False,
                                   is_relation=False, db_collation=None, has_db_default=lambda: False,
                                   db_type=lambda connection: f'varchar({width})')

        row = ('value', 'varchar(100)', None, 'NO', '', None, '')
        with self.assertRaisesMessage(MigrationRecoveryError, 'sample.value'):
            self.editor._verify_column('sample', field(50), row, {}, allow_wider=True)
        self.editor.target_fields['sample', 'value'] = field(100)
        self.editor._verify_column('sample', field(50), row, {}, allow_wider=True)
        with self.assertRaisesMessage(MigrationRecoveryError, 'sample.value'):
            self.editor._verify_column('sample', field(50), row[:3] + ('YES',) + row[4:], {}, allow_wider=True)

    @patch('apps.system.migration_recovery.MigrationLoader')
    def test_editor_scope_is_restored_when_migration_fails(self, loader):
        original = self.connection.SchemaEditorClass
        with self.assertRaises(RuntimeError):
            with recovery_schema_editor(self.connection):
                self.assertTrue(issubclass(self.connection.SchemaEditorClass, RecoverySchemaEditor))
                raise RuntimeError('migration failed')
        self.assertIs(self.connection.SchemaEditorClass, original)
