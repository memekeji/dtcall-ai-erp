# DEPRECATED: schema 已通过迁移 finance.0007_expense_approval 覆盖，
# 此文件保留仅作参考，运行时自动修复调用已从 schema_startup.repair_known_mysql_drift 移除。
# 管理命令 repair_finance_expense_schema 保留作手动紧急恢复工具，正常部署无需使用。
"""Targeted repair for the finance expense approval schema drift."""

from __future__ import annotations

from dataclasses import dataclass

from django.db import models

from apps.finance.models import Expense


class FinanceExpenseSchemaRepairError(RuntimeError):
    """The live expense table is not safe to repair automatically."""


@dataclass(frozen=True)
class FinanceExpenseSchemaStatus:
    table_present: bool
    target_table_present: bool
    column_present: bool
    unique_constraint_present: bool
    foreign_key_present: bool
    foreign_key_conflict: bool
    constraint_names: tuple[str, ...] = ()

    @property
    def complete(self):
        return (
            self.table_present
            and self.target_table_present
            and self.column_present
            and self.unique_constraint_present
            and self.foreign_key_present
            and not self.foreign_key_conflict
        )


def _normalized(value, converter):
    return converter(str(value))


def _column_names(connection, table_name):
    with connection.cursor() as cursor:
        description = connection.introspection.get_table_description(cursor, table_name)
    converter = connection.introspection.identifier_converter
    return {_normalized(column.name, converter) for column in description}


def _constraint_columns(constraint, converter):
    return tuple(_normalized(column, converter) for column in constraint.get("columns", ()))


def _expected_foreign_key(field, converter):
    target_model = field.remote_field.model
    target_field = field.target_field
    return (
        _normalized(target_model._meta.db_table, converter),
        _normalized(target_field.column, converter),
    )


def _table_exists(connection, table_name):
    with connection.cursor() as cursor:
        tables = connection.introspection.table_names(cursor)
    converter = connection.introspection.identifier_converter
    expected = _normalized(table_name, converter)
    return any(_normalized(table, converter) == expected for table in tables)


def inspect_finance_expense_schema(connection, model=Expense):
    """Return the physical state required by ``finance.0007``."""
    if connection.vendor != "mysql":
        raise FinanceExpenseSchemaRepairError("财务报销审批结构修复仅支持 MySQL")

    table_name = model._meta.db_table
    if not _table_exists(connection, table_name):
        return FinanceExpenseSchemaStatus(
            table_present=False,
            target_table_present=False,
            column_present=False,
            unique_constraint_present=False,
            foreign_key_present=False,
            foreign_key_conflict=False,
        )

    field = model._meta.get_field("approval")
    converter = connection.introspection.identifier_converter
    target_table_present = _table_exists(
        connection, field.remote_field.model._meta.db_table
    )
    column_name = _normalized(field.column, converter)
    columns = _column_names(connection, table_name)
    with connection.cursor() as cursor:
        constraints = connection.introspection.get_constraints(cursor, table_name)

    unique_constraint_present = False
    foreign_key_present = False
    foreign_key_conflict = False
    expected_foreign_key = _expected_foreign_key(field, converter)
    for constraint in constraints.values():
        if _constraint_columns(constraint, converter) != (column_name,):
            continue
        if constraint.get("unique"):
            unique_constraint_present = True
        foreign_key = constraint.get("foreign_key")
        if foreign_key:
            normalized_foreign_key = tuple(
                _normalized(item, converter) for item in foreign_key
            )
            if normalized_foreign_key == expected_foreign_key:
                foreign_key_present = True
            else:
                foreign_key_conflict = True

    return FinanceExpenseSchemaStatus(
        table_present=True,
        target_table_present=target_table_present,
        column_present=column_name in columns,
        unique_constraint_present=unique_constraint_present,
        foreign_key_present=foreign_key_present,
        foreign_key_conflict=foreign_key_conflict,
        constraint_names=tuple(constraints),
    )


def _assert_no_orphan_approval_ids(connection, model=Expense):
    field = model._meta.get_field("approval")
    target_model = field.remote_field.model
    target_field = field.target_field
    quote = connection.ops.quote_name
    expense_table = quote(model._meta.db_table)
    approval_table = quote(target_model._meta.db_table)
    expense_alias = quote("expense_check")
    approval_alias = quote("approval_check")
    approval_column = quote(field.column)
    approval_pk = quote(target_field.column)
    query = (
        f"SELECT DISTINCT {expense_alias}.{approval_column} "
        f"FROM {expense_table} AS {expense_alias} "
        f"LEFT JOIN {approval_table} AS {approval_alias} "
        f"ON {expense_alias}.{approval_column} = {approval_alias}.{approval_pk} "
        f"WHERE {expense_alias}.{approval_column} IS NOT NULL "
        f"AND {approval_alias}.{approval_pk} IS NULL LIMIT 20"
    )
    with connection.cursor() as cursor:
        cursor.execute(query)
        orphan_ids = [row[0] for row in cursor.fetchall()]
    if orphan_ids:
        raise FinanceExpenseSchemaRepairError(
            "finance_expense.approval_id 存在无对应审批记录的值，"
            f"无法安全创建外键：{orphan_ids}"
        )


def repair_finance_expense_schema(connection, model=Expense):
    """Repair only the schema represented by ``finance.0007``.

    The function adds missing constraints only after validating existing
    references. It never drops or renames an existing constraint.
    """
    status = inspect_finance_expense_schema(connection, model=model)
    if not status.table_present:
        raise FinanceExpenseSchemaRepairError("缺少财务报销数据表: finance_expense")
    if not status.target_table_present:
        raise FinanceExpenseSchemaRepairError("缺少审批数据表: mimu_approval")

    field = model._meta.get_field("approval")
    if status.foreign_key_conflict:
        raise FinanceExpenseSchemaRepairError(
            "finance_expense.approval_id 已存在指向错误目标的外键，拒绝自动修改"
        )

    if not status.column_present:
        with connection.schema_editor() as schema_editor:
            schema_editor.add_field(model, field)
        status = inspect_finance_expense_schema(connection, model=model)

    if status.foreign_key_conflict:
        raise FinanceExpenseSchemaRepairError(
            "finance_expense.approval_id 已存在指向错误目标的外键，拒绝自动修改"
        )

    if not status.foreign_key_present:
        _assert_no_orphan_approval_ids(connection, model=model)

    if not status.unique_constraint_present or not status.foreign_key_present:
        unique_name = "finance_expense_approval_id_uniq"
        if not status.unique_constraint_present and unique_name in status.constraint_names:
            raise FinanceExpenseSchemaRepairError(
                f"约束 {unique_name} 已存在但不是 approval_id 唯一约束，拒绝自动修改"
            )
        with connection.schema_editor() as schema_editor:
            if not status.unique_constraint_present:
                schema_editor.add_constraint(
                    model,
                    models.UniqueConstraint(
                        fields=("approval",), name=unique_name
                    ),
                )
            if not status.foreign_key_present:
                schema_editor.execute(
                    schema_editor._create_fk_sql(
                        model,
                        field,
                        "_fk_%(to_table)s_%(to_column)s",
                    )
                )

    repaired = inspect_finance_expense_schema(connection, model=model)
    if not repaired.complete:
        raise FinanceExpenseSchemaRepairError(
            "财务报销审批结构修复后校验失败："
            f"column={repaired.column_present}, "
            f"unique={repaired.unique_constraint_present}, "
            f"foreign_key={repaired.foreign_key_present}"
        )
    return repaired
