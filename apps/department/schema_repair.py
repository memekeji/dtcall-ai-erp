# DEPRECATED: schema 已通过迁移 department.0003_department_normalized_name_unique 覆盖，
# 此文件保留仅作参考，运行时自动修复调用已从 schema_startup.repair_known_mysql_drift 移除。
# 管理命令 repair_department_schema 保留作手动紧急恢复工具，正常部署无需使用。
"""Targeted, idempotent repair for the department name normalization schema."""

from __future__ import annotations

from dataclasses import dataclass

from apps.department.models import Department


class DepartmentSchemaRepairError(RuntimeError):
    """The live department table is not safe to repair automatically."""


@dataclass(frozen=True)
class DepartmentSchemaStatus:
    column_present: bool
    constraint_present: bool

    @property
    def complete(self):
        return self.column_present and self.constraint_present


def _column_names(connection, table_name):
    with connection.cursor() as cursor:
        description = connection.introspection.get_table_description(cursor, table_name)
    converter = connection.introspection.identifier_converter
    return {converter(column.name) for column in description}


def inspect_department_schema(connection, model=Department):
    """Return the physical state required by the deployed Department model."""
    if connection.vendor != "mysql":
        raise DepartmentSchemaRepairError("部门结构修复仅支持 MySQL")

    table_name = model._meta.db_table
    with connection.cursor() as cursor:
        tables = set(connection.introspection.table_names(cursor))
    if table_name not in tables:
        raise DepartmentSchemaRepairError(f"缺少部门数据表: {table_name}")

    converter = connection.introspection.identifier_converter
    normalized_name = converter(model._meta.get_field("normalized_name").column)
    columns = _column_names(connection, table_name)
    with connection.cursor() as cursor:
        constraints = connection.introspection.get_constraints(cursor, table_name)

    return DepartmentSchemaStatus(
        column_present=normalized_name in columns,
        constraint_present="department_parent_normalized_name_uniq" in constraints,
    )


def repair_department_schema(connection, model=Department):
    """Create only the missing column and named unique constraint.

    This repairs deployments where Django recorded department migration 0003
    before its MySQL DDL was committed. It intentionally does not run or fake
    unrelated migrations.
    """
    status = inspect_department_schema(connection, model=model)
    field = model._meta.get_field("normalized_name")
    constraint = next(
        item
        for item in model._meta.constraints
        if item.name == "department_parent_normalized_name_uniq"
    )

    with connection.schema_editor() as schema_editor:
        if not status.column_present:
            schema_editor.add_field(model, field)
        if not status.constraint_present:
            schema_editor.add_constraint(model, constraint)

    repaired = inspect_department_schema(connection, model=model)
    if not repaired.complete:
        raise DepartmentSchemaRepairError("部门结构修复后校验失败")
    return repaired
