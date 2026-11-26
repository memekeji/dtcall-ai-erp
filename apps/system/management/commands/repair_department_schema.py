"""Repair the recorded-but-missing department normalization schema."""

from django.core.management.base import BaseCommand, CommandError
from django.db import connections
from django.db.migrations.recorder import MigrationRecorder

from apps.department.schema_repair import (
    DepartmentSchemaRepairError,
    inspect_department_schema,
    repair_department_schema,
)


class Command(BaseCommand):
    help = "校验并修复部门规范化名称字段，不执行其他应用迁移"

    def add_arguments(self, parser):
        parser.add_argument("--database", default="default")
        parser.add_argument("--check", action="store_true")
        parser.add_argument("--record-migration", action="store_true")

    def handle(self, *args, **options):
        connection = connections[options["database"]]
        try:
            if options["check"]:
                status = inspect_department_schema(connection)
                if not status.complete:
                    raise CommandError("部门结构不完整")
                self.stdout.write(self.style.SUCCESS("部门结构校验通过"))
                return

            status = repair_department_schema(connection)
        except DepartmentSchemaRepairError as exc:
            raise CommandError(str(exc)) from exc

        if options["record_migration"]:
            recorder = MigrationRecorder(connection)
            if ("department", "0003_department_normalized_name_unique") not in (
                recorder.applied_migrations()
            ):
                recorder.record_applied(
                    "department", "0003_department_normalized_name_unique"
                )

        self.stdout.write(
            self.style.SUCCESS(
                "部门结构已就绪 "
                f"(normalized_name={status.column_present}, "
                f"unique_constraint={status.constraint_present})"
            )
        )
