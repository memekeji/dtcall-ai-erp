from types import SimpleNamespace
from unittest.mock import patch

from django.db.migrations.operations.fields import AddField, AlterField
from django.db.migrations.operations.models import CreateModel
from django.db.migrations.operations.special import RunPython
from django.test import SimpleTestCase

from apps.system.migration_recovery import operation_is_already_satisfied


class IdempotentMigrationRecoveryTests(SimpleTestCase):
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
