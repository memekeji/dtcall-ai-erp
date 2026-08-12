import importlib
from types import SimpleNamespace
from unittest.mock import MagicMock

from django.test import SimpleTestCase


migration = importlib.import_module(
    "apps.spider.migrations.0003_remove_fieldevidence_spider_evidence_field_uniq_and_more"
)


class LegacyConstraintMigrationTests(SimpleTestCase):
    def test_column_exists_returns_true_for_partially_applied_field_value_hash(self):
        schema_editor = MagicMock()
        cursor = MagicMock()
        schema_editor.connection.cursor.return_value.__enter__.return_value = cursor
        schema_editor.connection.introspection.get_table_description.return_value = [
            SimpleNamespace(name="field_value_hash"),
        ]
        schema_editor.connection.introspection.identifier_converter.side_effect = str

        self.assertTrue(
            migration.column_exists(
                schema_editor,
                "spider_fieldevidence",
                "field_value_hash",
            )
        )

    def test_add_field_skips_existing_column_from_partially_applied_migration(self):
        field_evidence = MagicMock()
        field_evidence._meta.db_table = "spider_fieldevidence"
        apps = MagicMock()
        apps.get_model.return_value = field_evidence
        schema_editor = MagicMock()
        cursor = MagicMock()
        schema_editor.connection.cursor.return_value.__enter__.return_value = cursor
        schema_editor.connection.introspection.get_table_description.return_value = [
            SimpleNamespace(name="field_value_hash"),
        ]
        schema_editor.connection.introspection.identifier_converter.side_effect = str

        migration.add_field_value_hash_if_missing(apps, schema_editor)

        schema_editor.add_field.assert_not_called()

    def test_constraint_exists_returns_false_when_legacy_mysql_index_is_absent(self):
        schema_editor = MagicMock()
        cursor = MagicMock()
        schema_editor.connection.cursor.return_value.__enter__.return_value = cursor
        schema_editor.connection.introspection.get_constraints.return_value = {}

        self.assertFalse(
            migration.constraint_exists(
                schema_editor,
                "spider_fieldevidence",
                "spider_evidence_field_uniq",
            )
        )

    def test_constraint_exists_returns_true_when_legacy_mysql_index_is_present(self):
        schema_editor = MagicMock()
        cursor = MagicMock()
        schema_editor.connection.cursor.return_value.__enter__.return_value = cursor
        schema_editor.connection.introspection.get_constraints.return_value = {
            "spider_evidence_field_uniq": {"unique": True},
        }

        self.assertTrue(
            migration.constraint_exists(
                schema_editor,
                "spider_fieldevidence",
                "spider_evidence_field_uniq",
            )
        )

    def test_add_field_value_constraint_skips_existing_index_from_partial_migration(self):
        field_evidence = MagicMock()
        field_evidence._meta.db_table = "spider_fieldevidence"
        apps = MagicMock()
        apps.get_model.return_value = field_evidence
        schema_editor = MagicMock()
        cursor = MagicMock()
        schema_editor.connection.cursor.return_value.__enter__.return_value = cursor
        schema_editor.connection.introspection.get_constraints.return_value = {
            "spider_evidence_value_uniq": {"unique": True},
        }

        migration.add_field_value_constraint_if_missing(apps, schema_editor)

        schema_editor.add_constraint.assert_not_called()

    def test_create_enterprise_identity_lock_skips_existing_table_from_partial_migration(self):
        enterprise_identity_lock = MagicMock()
        enterprise_identity_lock._meta.db_table = "spider_enterpriseidentitylock"
        to_state = MagicMock()
        to_state.apps.get_model.return_value = enterprise_identity_lock
        schema_editor = MagicMock()
        schema_editor.connection.introspection.table_names.return_value = [
            "spider_enterpriseidentitylock",
        ]

        operation = migration.enterprise_identity_lock_model_operation()
        operation.database_forwards("spider", schema_editor, MagicMock(), to_state)

        schema_editor.create_model.assert_not_called()
