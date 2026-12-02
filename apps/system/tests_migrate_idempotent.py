from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from django.db.backends.ddl_references import Columns, Statement, Table
from django.db.backends.mysql.schema import DatabaseSchemaEditor
from django.test import SimpleTestCase

from apps.system.migration_recovery import MigrationRecoveryError, RecoverySchemaEditor, recovery_schema_editor


class MigrationRecoveryTests(SimpleTestCase):
    def setUp(self):
        self.connection = MagicMock(mysql_is_mariadb=False)
        self.editor = RecoverySchemaEditor(self.connection, atomic=False)
        self.editor.target_fields = {}
        self.cursor = self.connection.cursor.return_value.__enter__.return_value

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
        for row in [('(`value` >= 0)', 'NO'), ('(`value` > 0)', 'YES')]:
            self.cursor.fetchall.return_value = [row]
            with self.assertRaisesMessage(MigrationRecoveryError, 'sample.positive_value'):
                self.editor.execute(sql)
        execute.assert_not_called()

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
