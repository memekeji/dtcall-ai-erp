"""Migration recovery primitives for interrupted MySQL deployments.

This module deliberately works at Django migration-operation level.  Catching
``ALTER TABLE`` errors is unsafe: the same MySQL error code can describe a
partially applied operation or an unrelated schema conflict.
"""

from __future__ import annotations

import logging
import re

from django.db.migrations.executor import MigrationExecutor
from django.db.migrations.operations.fields import AddField, AlterField, RemoveField
from django.db.migrations.operations.models import (
    AddConstraint,
    AddIndex,
    CreateModel,
    RemoveConstraint,
    RemoveIndex,
    RenameField,
)
from django.db.migrations.operations.special import RunPython
from django.db.transaction import atomic


logger = logging.getLogger(__name__)


def _table_names(connection):
    with connection.cursor() as cursor:
        return set(connection.introspection.table_names(cursor))


def _columns(connection, table_name):
    with connection.cursor() as cursor:
        description = connection.introspection.get_table_description(cursor, table_name)
    converter = connection.introspection.identifier_converter
    return {converter(column.name) for column in description}


def _constraints(connection, table_name):
    with connection.cursor() as cursor:
        return connection.introspection.get_constraints(cursor, table_name)


class MigrationRecoveryError(RuntimeError):
    """The live schema is neither safely complete nor safely creatable."""


class ResumeSoftDeleteIndex(AlterField):
    """Resume CRM 0003, where AlterField only adds a deleted_at index."""

    def database_forwards(self, app_label, schema_editor, from_state, to_state):
        connection = schema_editor.connection
        model = to_state.apps.get_model(app_label, self.model_name)
        if (connection.vendor == "mysql" and not schema_editor.collect_sql
                and self.allow_migrate_model(connection.alias, model)):
            table = model._meta.db_table
            field = model._meta.get_field(self.name)
            column = field.column
            name = schema_editor._create_index_name(table, [column])
            with connection.cursor() as cursor:
                cursor.execute(f"SHOW INDEX FROM {schema_editor.quote_name(table)}")
                parts = [row for row in cursor.fetchall() if row[2] == name]
                if parts:
                    cursor.execute(f"SHOW FULL COLUMNS FROM {schema_editor.quote_name(table)} WHERE Field = %s", [column])
                    definition = cursor.fetchone()
            if parts:
                if len(parts) == 1:
                    row = parts[0]
                    visibility = row[13] if len(row) > 13 else None
                    visible = visibility is None or visibility == ("NO" if connection.mysql_is_mariadb else "YES")
                    if (row[1] == 1 and row[4:6] == (column, "A") and row[7] is None
                            and row[10] == "BTREE" and visible and definition
                            and definition[1].lower() == field.db_type(connection) and definition[3] == "YES"
                            and definition[5] is None and definition[6] == ""):
                        return
                raise MigrationRecoveryError(f"已有索引结构与预期不符：{table}.{name}")
        return super().database_forwards(app_label, schema_editor, from_state, to_state)


def _mysql_column_type(value):
    value = value.lower().strip()
    value = re.sub(r"^(bigint|int|integer|smallint)\(\d+\)", r"\1", value)
    return {"integer": "int", "integer unsigned": "int unsigned", "bool": "tinyint(1)"}.get(value, value)


class ResumeAIOperationModel(CreateModel):
    """Resume AI 0008, including foreign keys Django adds after CREATE TABLE."""

    def database_forwards(self, app_label, schema_editor, from_state, to_state):
        connection = schema_editor.connection
        model = to_state.apps.get_model(app_label, self.name)
        table = model._meta.db_table
        if (connection.vendor != "mysql" or schema_editor.collect_sql
                or not self.allow_migrate_model(connection.alias, model)
                or table not in _table_names(connection)):
            return super().database_forwards(app_label, schema_editor, from_state, to_state)

        # These four historical models have only column-level keys and FKs.
        # ponytail: extend this check if these historical table definitions gain named constraints.
        fields = {field.column: field for field in model._meta.local_fields}
        with connection.cursor() as cursor:
            if connection.introspection.get_storage_engine(cursor, table) != "InnoDB":
                raise MigrationRecoveryError(f"已有表的存储引擎不符合预期：{table}")
            description = {column.name: column for column in connection.introspection.get_table_description(cursor, table)}
            cursor.execute(f"SHOW FULL COLUMNS FROM {schema_editor.quote_name(table)}")
            columns = {row[0]: row for row in cursor.fetchall()}
        if fields.keys() != columns.keys():
            raise MigrationRecoveryError(f"已有表的列与预期不符：{table}")
        constraints = _constraints(connection, table)
        missing_fks = []
        for column, field in fields.items():
            row = columns[column]
            expected = field.db_type(connection)
            expected_auto = expected.lower().endswith(" auto_increment")
            expected_type = _mysql_column_type(expected.lower().removesuffix(" auto_increment"))
            actual_type = "json" if description[column].has_json_constraint else _mysql_column_type(row[1])
            if (actual_type != expected_type or (row[3] == "YES") != field.null
                    or (row[6] == "auto_increment") != expected_auto or row[5] is not None
                    or row[6] not in {"", "auto_increment"}):
                raise MigrationRecoveryError(f"已有列的定义与预期不符：{table}.{column}")
            keys = [key for key in constraints.values() if list(key["columns"]) == [column]]
            if field.primary_key and not any(key["primary_key"] for key in keys):
                raise MigrationRecoveryError(f"已有表缺少主键：{table}.{column}")
            if field.unique and not any(key["unique"] for key in keys):
                raise MigrationRecoveryError(f"已有表缺少唯一键：{table}.{column}")
            if field.is_relation and field.db_constraint:
                expected_fk = (field.target_field.model._meta.db_table, field.target_field.column)
                actual_fks = {key["foreign_key"] for key in keys if key["foreign_key"]}
                if actual_fks - {expected_fk}:
                    raise MigrationRecoveryError(f"已有外键引用与预期不符：{table}.{column}")
                if not actual_fks:
                    missing_fks.append(field)
        for field in missing_fks:
            schema_editor.execute(schema_editor._create_fk_sql(model, field, "_fk_%(to_table)s_%(to_column)s"))


def _field_exists(connection, model, field):
    if field.many_to_many:
        return field.remote_field.through._meta.db_table in _table_names(connection)
    return (
        model._meta.db_table in _table_names(connection)
        and connection.introspection.identifier_converter(field.column)
        in _columns(connection, model._meta.db_table)
    )


def _constraint_is_database_noop(operation, model, schema_editor):
    """Return true only where Django itself emits no MySQL DDL for a constraint."""
    constraint = operation.constraint
    return constraint.create_sql(model, schema_editor) is None


def _spider_extra_fields_normalization_completed(connection):
    """Detect the irreversible end state of spider migration 0012.

    ``0012`` creates the row-based replacement, transfers JSON values, and
    only then drops ``EnterpriseFiling.extra_fields``.  A missing legacy
    column together with the replacement table therefore proves that rerunning
    either the old add-column step or data conversion would be wrong.
    """
    tables = _table_names(connection)
    filing_table = "spider_enterprisefiling"
    replacement_table = "spider_enterprisefilingextrafield"
    return (
        filing_table in tables
        and replacement_table in tables
        and "extra_fields" not in _columns(connection, filing_table)
    )


def _model_columns_exist(connection, model, schema_editor):
    if model._meta.db_table not in _table_names(connection):
        return False
    existing_columns = _columns(connection, model._meta.db_table)
    converter = connection.introspection.identifier_converter
    has_all_columns = all(
        field.many_to_many
        or converter(field.column) in existing_columns
        for field in model._meta.local_fields
    )
    has_all_many_to_many_tables = all(
        field.remote_field.through._meta.db_table in _table_names(connection)
        for field in model._meta.local_many_to_many
    )
    has_all_indexes = all(
        index.name in _constraints(connection, model._meta.db_table)
        for index in model._meta.indexes
    )
    has_all_constraints = all(
        (
            constraint.name in _constraints(connection, model._meta.db_table)
            or constraint.create_sql(model, schema_editor) is None
        )
        for constraint in model._meta.constraints
    )
    return (
        has_all_columns
        and has_all_many_to_many_tables
        and has_all_indexes
        and has_all_constraints
    )


def operation_is_already_satisfied(
    operation,
    migration,
    app_label,
    old_state,
    to_state,
    connection,
    schema_editor,
):
    """Whether a schema operation is demonstrably already reflected in MySQL.

    Only operations with an exact, inspectable end condition return ``True``.
    Alterations and data operations deliberately return ``False`` so their
    normal Django implementation remains responsible for success or failure.
    """
    migration_key = f"{migration.app_label}.{migration.name}"
    if (
        migration_key == "spider.0010_enterprise_website_resolution"
        and isinstance(operation, AddField)
        and operation.model_name == "enterprisefiling"
        and operation.name == "extra_fields"
    ):
        return _spider_extra_fields_normalization_completed(connection)

    if (
        migration_key == "spider.0012_normalize_enterprise_filing_extra_fields"
        and isinstance(operation, RunPython)
    ):
        return _spider_extra_fields_normalization_completed(connection)

    # These operations have no safe generic inspection predicate. In
    # particular, data migrations must never be marked complete from schema.
    if isinstance(operation, (AlterField, ResumeAIOperationModel)) or not isinstance(
        operation,
        (
            CreateModel,
            AddField,
            RemoveField,
            AddIndex,
            RemoveIndex,
            AddConstraint,
            RemoveConstraint,
            RenameField,
        ),
    ):
        return False

    apps = to_state.apps

    if isinstance(operation, CreateModel):
        model = apps.get_model(app_label, operation.name)
        return _model_columns_exist(connection, model, schema_editor)

    if isinstance(operation, AddField):
        model = apps.get_model(app_label, operation.model_name)
        return _field_exists(connection, model, model._meta.get_field(operation.name))

    if isinstance(operation, RemoveField):
        model = old_state.apps.get_model(app_label, operation.model_name)
        field = model._meta.get_field(operation.name)
        return not _field_exists(connection, model, field)

    if isinstance(operation, AddIndex):
        model = apps.get_model(app_label, operation.model_name)
        return operation.index.name in _constraints(connection, model._meta.db_table)

    if isinstance(operation, RemoveIndex):
        model = apps.get_model(app_label, operation.model_name)
        return operation.name not in _constraints(connection, model._meta.db_table)

    if isinstance(operation, AddConstraint):
        model = apps.get_model(app_label, operation.model_name)
        return (
            operation.constraint.name in _constraints(connection, model._meta.db_table)
            or _constraint_is_database_noop(operation, model, schema_editor)
        )

    if isinstance(operation, RemoveConstraint):
        model = apps.get_model(app_label, operation.model_name)
        return operation.name not in _constraints(connection, model._meta.db_table)

    if isinstance(operation, RenameField):
        old_model = old_state.apps.get_model(app_label, operation.model_name)
        model = apps.get_model(app_label, operation.model_name)
        table_name = old_model._meta.db_table
        columns = _columns(connection, table_name)
        converter = connection.introspection.identifier_converter
        new_column = converter(model._meta.get_field(operation.new_name).column)
        old_column = converter(old_model._meta.get_field(operation.old_name).column)
        return new_column in columns and old_column not in columns

    return False


def apply_recovered_migration(migration, project_state, schema_editor):
    """Apply one migration, skipping only inspected, already-complete DDL."""
    for operation in migration.operations:
        old_state = project_state.clone()
        operation.state_forwards(migration.app_label, project_state)

        already_satisfied = operation_is_already_satisfied(
            operation,
            migration,
            migration.app_label,
            old_state,
            project_state,
            schema_editor.connection,
            schema_editor,
        )
        if already_satisfied:
            logger.warning(
                "Migration recovery skipped verified operation %s in %s.%s",
                operation.describe(),
                migration.app_label,
                migration.name,
            )
            continue

        if isinstance(operation, CreateModel) and not isinstance(operation, ResumeAIOperationModel) and (
            project_state.apps.get_model(migration.app_label, operation.name)._meta.db_table
            in _table_names(schema_editor.connection)
        ):
            raise MigrationRecoveryError(
                "Migration recovery found a partially created table: "
                f"{project_state.apps.get_model(migration.app_label, operation.name)._meta.db_table}. "
                "No migration was recorded for this operation."
            )

        atomic_operation = operation.atomic or (
            migration.atomic and operation.atomic is not False
        )
        if not schema_editor.atomic_migration and atomic_operation:
            with atomic(schema_editor.connection.alias):
                operation.database_forwards(
                    migration.app_label, schema_editor, old_state, project_state
                )
        else:
            operation.database_forwards(
                migration.app_label, schema_editor, old_state, project_state
            )
    return project_state


class IdempotentMigrationExecutor(MigrationExecutor):
    """Django executor that resumes only operations verified as complete."""

    def apply_migration(self, state, migration, fake=False, fake_initial=False):
        migration_recorded = False
        if self.progress_callback:
            self.progress_callback("apply_start", migration, fake)

        if not fake and fake_initial:
            fake, state = self.detect_soft_applied(state, migration)

        if not fake:
            with self.connection.schema_editor(atomic=migration.atomic) as schema_editor:
                state = apply_recovered_migration(migration, state, schema_editor)
                if not schema_editor.deferred_sql:
                    self.record_migration(migration)
                    migration_recorded = True

        if not migration_recorded:
            self.record_migration(migration)
        if self.progress_callback:
            self.progress_callback("apply_success", migration, fake)
        return state
