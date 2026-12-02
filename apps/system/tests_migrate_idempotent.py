from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from django.db.migrations.operations.fields import AddField, AlterField
from django.db.migrations.operations.models import CreateModel
from django.db.migrations.operations.special import RunPython
from django.test import SimpleTestCase

from apps.system.migration_recovery import (
    MigrationRecoveryError,
    ResumeAIOperationModel,
    ResumeSoftDeleteIndex,
    operation_is_already_satisfied,
)


class IdempotentMigrationRecoveryTests(SimpleTestCase):
    @patch.object(ResumeSoftDeleteIndex, 'allow_migrate_model', return_value=True)
    @patch.object(AlterField, 'database_forwards')
    def test_soft_delete_index_must_match_definition(self, forwards, _allowed):
        operation = ResumeSoftDeleteIndex('rule', 'deleted_at', None)
        state = MagicMock()
        state.apps.get_model.return_value._meta.get_field.return_value = SimpleNamespace(
            column='deleted_at', db_type=lambda connection: 'datetime(6)',
        )
        editor = MagicMock(collect_sql=False)
        editor.connection.vendor = 'mysql'
        editor.connection.mysql_is_mariadb = False
        editor._create_index_name.return_value = 'existing_index'
        cursor = editor.connection.cursor.return_value.__enter__.return_value
        cursor.fetchall.return_value = []
        operation.database_forwards('crm', editor, state, state)
        forwards.assert_called_once_with('crm', editor, state, state)
        forwards.reset_mock()

        index = ('rule', 1, 'existing_index', 1, 'deleted_at', 'A', 0, None, None, 'YES', 'BTREE', '', '', 'YES')
        cursor.fetchall.return_value = [index]
        cursor.fetchone.return_value = ('deleted_at', 'datetime(6)', None, 'YES', 'MUL', None, '')
        operation.database_forwards('crm', editor, state, state)
        cursor.fetchall.return_value = [index[:-1] + ('NO',)]
        with self.assertRaises(MigrationRecoveryError):
            operation.database_forwards('crm', editor, state, state)
        forwards.assert_not_called()

    @patch.object(ResumeAIOperationModel, 'allow_migrate_model', return_value=True)
    @patch('apps.system.migration_recovery._constraints', return_value={})
    @patch('apps.system.migration_recovery._table_names', return_value={'ai_operation'})
    def test_existing_ai_table_repairs_fk_only_after_column_validation(self, _tables, _keys, _allowed):
        operation = ResumeAIOperationModel('AIOperation', fields=[])
        state = MagicMock()
        model = state.apps.get_model.return_value
        model._meta.db_table = 'ai_operation'
        field = MagicMock(column='user_id', null=False, primary_key=False, unique=False)
        field.db_type.return_value = 'bigint'
        model._meta.local_fields = [field]
        editor = MagicMock(collect_sql=False)
        editor.connection.vendor = 'mysql'
        introspection = editor.connection.introspection
        introspection.get_storage_engine.return_value = 'InnoDB'
        introspection.get_table_description.return_value = [SimpleNamespace(name='user_id', has_json_constraint=False)]
        cursor = editor.connection.cursor.return_value.__enter__.return_value
        cursor.fetchall.return_value = [('user_id', 'int', None, 'NO', '', None, '')]
        with self.assertRaises(MigrationRecoveryError):
            operation.database_forwards('ai', editor, state, state)
        editor.execute.assert_not_called()
        cursor.fetchall.return_value = [('user_id', 'bigint', None, 'NO', '', None, '')]
        operation.database_forwards('ai', editor, state, state)
        editor._create_fk_sql.assert_called_once_with(model, field, '_fk_%(to_table)s_%(to_column)s')
        editor.execute.assert_called_once_with(editor._create_fk_sql.return_value)

    def test_data_operations_are_never_silently_skipped(self):
        operation = RunPython(lambda apps, schema_editor: None)

        self.assertFalse(
            operation_is_already_satisfied(
                operation, SimpleNamespace(app_label="system", name="0001"),
                "system", None, None, None, None
            )
        )

    @patch("apps.system.migration_recovery._constraints", return_value={})
    @patch("apps.system.migration_recovery._columns", return_value={"id"})
    @patch("apps.system.migration_recovery._table_names", return_value={"example"})
    def test_existing_table_with_missing_columns_is_not_marked_complete(
        self, _tables, _columns, _constraints
    ):
        field = SimpleNamespace(many_to_many=False, column="name")
        model = SimpleNamespace(
            _meta=SimpleNamespace(
                db_table="example",
                local_fields=[field],
                local_many_to_many=[],
                indexes=[],
                constraints=[],
            )
        )
        operation = CreateModel("Example", fields=[])
        state = SimpleNamespace(
            apps=SimpleNamespace(get_model=lambda app_label, name: model)
        )
        connection = SimpleNamespace(
            introspection=SimpleNamespace(identifier_converter=lambda name: name)
        )

        self.assertFalse(
            operation_is_already_satisfied(
                operation, SimpleNamespace(app_label="system", name="0001"),
                "system", None, state, connection, None
            )
        )

    def test_alter_field_is_never_silently_skipped(self):
        operation = AlterField("example", "name", None)

        self.assertFalse(
            operation_is_already_satisfied(
                operation, SimpleNamespace(app_label="system", name="0001"),
                "system", None, None, None, None
            )
        )

    @patch("apps.system.migration_recovery._columns", return_value={"id"})
    @patch(
        "apps.system.migration_recovery._table_names",
        return_value={"spider_enterprisefiling", "spider_enterprisefilingextrafield"},
    )
    def test_skips_obsolete_spider_json_field_after_verified_normalization(
        self, _tables, _columns
    ):
        operation = AddField("enterprisefiling", "extra_fields", None)

        self.assertTrue(
            operation_is_already_satisfied(
                operation,
                SimpleNamespace(
                    app_label="spider", name="0010_enterprise_website_resolution"
                ),
                "spider",
                None,
                None,
                SimpleNamespace(),
                None,
            )
        )

    @patch("apps.system.migration_recovery._columns", return_value={"id"})
    @patch(
        "apps.system.migration_recovery._table_names",
        return_value={"spider_enterprisefiling", "spider_enterprisefilingextrafield"},
    )
    def test_skips_spider_data_migration_only_after_verified_normalization(
        self, _tables, _columns
    ):
        operation = RunPython(lambda apps, schema_editor: None)

        self.assertTrue(
            operation_is_already_satisfied(
                operation,
                SimpleNamespace(
                    app_label="spider", name="0012_normalize_enterprise_filing_extra_fields"
                ),
                "spider",
                None,
                None,
                SimpleNamespace(),
                None,
            )
        )
