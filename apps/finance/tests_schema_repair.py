from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase

from apps.finance.schema_repair import (
    FinanceExpenseSchemaRepairError,
    inspect_finance_expense_schema,
    repair_finance_expense_schema,
)
from apps.system.management.commands.repair_finance_expense_schema import Command


def make_model():
    target_model = SimpleNamespace(_meta=SimpleNamespace(db_table="mimu_approval"))
    target_field = SimpleNamespace(column="id")
    field = SimpleNamespace(
        column="approval_id",
        remote_field=SimpleNamespace(model=target_model),
        target_field=target_field,
    )
    constraint = SimpleNamespace(name="finance_expense_approval_id_uniq")
    return SimpleNamespace(
        _meta=SimpleNamespace(
            db_table="finance_expense",
            get_field=lambda name: field,
        ),
        constraint=constraint,
    )


def make_connection(
    columns, constraints, tables=("finance_expense", "mimu_approval")
):
    from unittest.mock import MagicMock

    connection = MagicMock()
    connection.vendor = "mysql"
    connection.ops.quote_name.side_effect = lambda value: f"`{value}`"
    connection.introspection.identifier_converter.side_effect = str
    connection.introspection.table_names.return_value = list(tables)
    connection.introspection.get_table_description.return_value = [
        SimpleNamespace(name=name) for name in columns
    ]
    connection.introspection.get_constraints.return_value = constraints
    return connection


class FinanceExpenseSchemaRepairTests(SimpleTestCase):
    def test_inspection_requires_unique_index_and_expected_foreign_key(self):
        constraints = {
            "approval_fk": {
                "columns": ["approval_id"],
                "foreign_key": ("mimu_approval", "id"),
            },
            "approval_unique": {
                "columns": ["approval_id"],
                "unique": True,
            },
        }
        status = inspect_finance_expense_schema(
            make_connection(["id", "approval_id"], constraints), model=make_model()
        )

        self.assertTrue(status.complete)

    def test_repair_rejects_wrong_foreign_key_without_writing(self):
        constraints = {
            "wrong_fk": {
                "columns": ["approval_id"],
                "foreign_key": ("wrong_table", "id"),
            }
        }
        connection = make_connection(["id", "approval_id"], constraints)

        with self.assertRaises(FinanceExpenseSchemaRepairError):
            repair_finance_expense_schema(connection, model=make_model())

        connection.schema_editor.assert_not_called()

    @patch("apps.system.management.commands.repair_finance_expense_schema.MigrationRecorder")
    @patch("apps.system.management.commands.repair_finance_expense_schema.connections")
    def test_command_records_migration_only_after_complete_schema(
        self, connections, recorder_class
    ):
        connection = make_connection(
            ["id", "approval_id"],
            {
                "approval_fk": {
                    "columns": ["approval_id"],
                    "foreign_key": ("mimu_approval", "id"),
                },
                "approval_unique": {"columns": ["approval_id"], "unique": True},
            },
        )
        connections.__getitem__.return_value = connection
        recorder = recorder_class.return_value
        recorder.applied_migrations.return_value = set()

        Command().handle(database="default", check=False, record_migration=True)

        recorder.record_applied.assert_called_once_with(
            "finance", "0007_expense_approval"
        )


if __name__ == "__main__":
    import unittest

    unittest.main()
