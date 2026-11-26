"""Repair and, only after verification, record finance migration 0007."""

from django.core.management.base import BaseCommand, CommandError
from django.db import connections
from django.db.migrations.recorder import MigrationRecorder

from apps.finance.schema_repair import (
    FinanceExpenseSchemaRepairError,
    inspect_finance_expense_schema,
    repair_finance_expense_schema,
)


MIGRATION = ("finance", "0007_expense_approval")


class Command(BaseCommand):
    help = "校验并修复报销审批字段结构，结构完整后才可补记 finance.0007"

    def add_arguments(self, parser):
        parser.add_argument("--database", default="default")
        parser.add_argument("--check", action="store_true")
        parser.add_argument("--record-migration", action="store_true")

    def handle(self, *args, **options):
        connection = connections[options["database"]]
        if connection.vendor != "mysql":
            raise CommandError("repair_finance_expense_schema 仅支持 MySQL")

        recorder = MigrationRecorder(connection)
        applied = MIGRATION in recorder.applied_migrations()
        try:
            status = inspect_finance_expense_schema(connection)
            if not status.table_present and not applied:
                self.stdout.write("finance.0007 尚未到执行阶段，交由 Django 迁移创建财务报销表")
                return
            if not status.target_table_present and not applied:
                self.stdout.write("审批表尚未创建，交由 Django 先完成 finance.0007 的依赖迁移")
                return

            if not status.column_present and not applied:
                if options["check"]:
                    raise CommandError("finance_expense.approval_id 尚未创建")
                self.stdout.write("approval_id 尚未创建，交由 Django 迁移执行 finance.0007")
                return

            if not status.complete:
                status = repair_finance_expense_schema(connection)

            if options["record_migration"] and not applied:
                recorder.record_applied(*MIGRATION)
                applied = True
        except FinanceExpenseSchemaRepairError as exc:
            raise CommandError(str(exc)) from exc

        if options["check"] and not status.complete:
            raise CommandError("finance_expense.approval_id 结构不完整")
        if options["check"] and not applied:
            raise CommandError("finance.0007 尚未记录为已应用")

        self.stdout.write(
            self.style.SUCCESS(
                "财务报销审批结构已就绪 "
                f"(column={status.column_present}, "
                f"unique={status.unique_constraint_present}, "
                f"foreign_key={status.foreign_key_present}, "
                f"migration={'applied' if applied else 'unapplied'})"
            )
        )
