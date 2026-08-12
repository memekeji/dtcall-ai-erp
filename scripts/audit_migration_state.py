#!/usr/bin/env python3
"""Report unapplied Django migrations against the live schema without writes."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path


PROJECT_ROOT = Path(os.environ.get("DTCALL_PROJECT_ROOT", Path.cwd())).resolve()
sys.path.insert(0, str(PROJECT_ROOT))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "dtcall.settings")

import django  # noqa: E402

django.setup()

from django.db import connection  # noqa: E402
from django.db.migrations.executor import MigrationExecutor  # noqa: E402
from django.db.migrations.operations.fields import AddField  # noqa: E402
from django.db.migrations.operations.models import (  # noqa: E402
    AddConstraint,
    AddIndex,
    CreateModel,
)


def table_names():
    with connection.cursor() as cursor:
        return set(connection.introspection.table_names(cursor))


def column_names(table_name):
    with connection.cursor() as cursor:
        columns = connection.introspection.get_table_description(cursor, table_name)
    converter = connection.introspection.identifier_converter
    return {converter(column.name) for column in columns}


def constraint_names(table_name):
    with connection.cursor() as cursor:
        constraints = connection.introspection.get_constraints(cursor, table_name)
    return set(constraints)


def operation_status(migration, operation, apps, existing_tables):
    if isinstance(operation, CreateModel):
        model = apps.get_model(migration.app_label, operation.name)
        present = model._meta.db_table in existing_tables
        return {
            "kind": "CreateModel",
            "target": model._meta.db_table,
            "status": "present" if present else "missing",
        }

    if isinstance(operation, AddField):
        model = apps.get_model(migration.app_label, operation.model_name)
        table_name = model._meta.db_table
        field = model._meta.get_field(operation.name)
        present = (
            table_name in existing_tables
            and connection.introspection.identifier_converter(field.column)
            in column_names(table_name)
        )
        return {
            "kind": "AddField",
            "target": f"{table_name}.{field.column}",
            "status": "present" if present else "missing",
        }

    if isinstance(operation, AddIndex):
        model = apps.get_model(migration.app_label, operation.model_name)
        table_name = model._meta.db_table
        present = (
            table_name in existing_tables
            and operation.index.name in constraint_names(table_name)
        )
        return {
            "kind": "AddIndex",
            "target": f"{table_name}.{operation.index.name}",
            "status": "present" if present else "missing",
        }

    if isinstance(operation, AddConstraint):
        model = apps.get_model(migration.app_label, operation.model_name)
        table_name = model._meta.db_table
        present = (
            table_name in existing_tables
            and operation.constraint.name in constraint_names(table_name)
        )
        return {
            "kind": "AddConstraint",
            "target": f"{table_name}.{operation.constraint.name}",
            "status": "present" if present else "missing",
        }

    return {
        "kind": operation.__class__.__name__,
        "target": None,
        "status": "manual_review",
    }


def main():
    executor = MigrationExecutor(connection)
    targets = executor.loader.graph.leaf_nodes()
    plan = executor.migration_plan(targets)
    existing_tables = table_names()
    report = []

    for migration, backwards in plan:
        if backwards:
            continue
        state = executor.loader.project_state(
            (migration.app_label, migration.name), at_end=True
        )
        operations = [
            operation_status(migration, operation, state.apps, existing_tables)
            for operation in migration.operations
        ]
        report.append(
            {
                "migration": f"{migration.app_label}.{migration.name}",
                "initial": bool(migration.initial),
                "operations": operations,
            }
        )

    print(
        json.dumps(
            {
                "read_only": True,
                "database_vendor": connection.vendor,
                "unapplied_migrations": report,
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
