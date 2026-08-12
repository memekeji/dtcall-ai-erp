import importlib
from unittest.mock import MagicMock

from django.test import SimpleTestCase


migration = importlib.import_module(
    "apps.spider.migrations.0003_remove_fieldevidence_spider_evidence_field_uniq_and_more"
)


class LegacyConstraintMigrationTests(SimpleTestCase):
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
