from types import SimpleNamespace
from unittest.mock import MagicMock

from django.test import SimpleTestCase
from unittest.mock import patch

from apps.department.schema_repair import (
    DepartmentSchemaRepairError,
    inspect_department_schema,
    repair_department_schema,
)
from apps.system.management.commands.repair_department_schema import Command


def make_model():
    field = SimpleNamespace(column="normalized_name")
    constraint = SimpleNamespace(name="department_parent_normalized_name_uniq")
    return SimpleNamespace(
        _meta=SimpleNamespace(
            db_table="department_department",
            get_field=lambda name: field,
            constraints=[constraint],
        )
    )


def make_connection(columns, constraints, tables=("department_department",)):
    connection = MagicMock()
    connection.vendor = "mysql"
    connection.introspection.identifier_converter.side_effect = str
    connection.introspection.table_names.return_value = list(tables)
    connection.introspection.get_table_description.return_value = [
        SimpleNamespace(name=name) for name in columns
    ]
    connection.introspection.get_constraints.return_value = constraints
    return connection


class DepartmentSchemaRepairTests(SimpleTestCase):
    def test_inspection_detects_missing_column_and_constraint(self):
        status = inspect_department_schema(
            make_connection(["id"], {}), model=make_model()
        )

        self.assertFalse(status.column_present)
        self.assertFalse(status.constraint_present)
        self.assertFalse(status.complete)

    def test_repair_adds_only_missing_parts_then_requires_complete_schema(self):
        model = make_model()
        connection = make_connection(["id"], {})
        schema_editor = MagicMock()
        connection.schema_editor.return_value.__enter__.return_value = schema_editor
        connection.introspection.get_table_description.side_effect = [
            [SimpleNamespace(name="id")],
            [SimpleNamespace(name="id"), SimpleNamespace(name="normalized_name")],
        ]
        connection.introspection.get_constraints.side_effect = [
            {},
            {"department_parent_normalized_name_uniq": {}},
        ]

        status = repair_department_schema(connection, model=model)

        self.assertTrue(status.complete)
        schema_editor.add_field.assert_called_once_with(
            model, model._meta.get_field("normalized_name")
        )
        schema_editor.add_constraint.assert_called_once_with(
            model, model._meta.constraints[0]
        )

    def test_repair_rejects_non_mysql_database(self):
        connection = make_connection([], {})
        connection.vendor = "sqlite"

        with self.assertRaises(DepartmentSchemaRepairError):
            repair_department_schema(connection, model=make_model())

    @patch("apps.system.management.commands.repair_department_schema.repair_department_schema")
    @patch("apps.system.management.commands.repair_department_schema.MigrationRecorder")
    def test_command_records_only_the_verified_department_migration(
        self, recorder_class, repair
    ):
        repair.return_value = SimpleNamespace(complete=True, column_present=True, constraint_present=True)
        recorder = recorder_class.return_value
        recorder.applied_migrations.return_value = set()

        Command().handle(database="default", check=False, record_migration=True)

        recorder.record_applied.assert_called_once_with(
            "department", "0003_department_normalized_name_unique"
        )
