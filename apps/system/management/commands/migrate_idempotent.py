"""Resume interrupted MySQL migrations after verifying each skipped DDL operation."""

from __future__ import annotations

from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import connections

from apps.system.migration_checkpoint import CheckpointedMigrate
from apps.system.migration_recovery import MigrationRecoveryError, recovery_schema_editor


class Command(BaseCommand):
    help = "执行经结构校验的 MySQL 迁移恢复；未知差异立即中止"

    def add_arguments(self, parser):
        parser.add_argument("--database", default="default")
        parser.add_argument("--noinput", "--no-input", action="store_false", dest="interactive")
        parser.add_argument("--plan", action="store_true")

    def handle(self, *args, **options):
        connection = connections[options["database"]]
        if connection.vendor != "mysql":
            raise CommandError("migrate_idempotent 仅支持 MySQL")

        try:
            with recovery_schema_editor(connection):
                call_command(CheckpointedMigrate(connection), database=connection.alias, plan=options['plan'],
                             interactive=options['interactive'], verbosity=options['verbosity'],
                             stdout=self.stdout, stderr=self.stderr)
        except MigrationRecoveryError as error:
            raise CommandError(f'MySQL 迁移停止：{error}。请核对数据库备份和迁移历史，不要使用 --fake。') from error
