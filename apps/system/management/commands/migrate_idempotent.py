"""Resume interrupted MySQL migrations after verifying each skipped DDL operation."""

from __future__ import annotations

from django.core.management.base import BaseCommand, CommandError
from django.db import connections

from apps.system.migration_recovery import IdempotentMigrationExecutor


class Command(BaseCommand):
    help = "执行经结构校验的 MySQL 迁移恢复；未知差异立即中止"

    def add_arguments(self, parser):
        parser.add_argument("--database", default="default")
        parser.add_argument("--noinput", action="store_true")
        parser.add_argument("--plan", action="store_true")

    def handle(self, *args, **options):
        connection = connections[options["database"]]
        if connection.vendor != "mysql":
            raise CommandError("migrate_idempotent 仅支持 MySQL")

        executor = IdempotentMigrationExecutor(connection)
        targets = executor.loader.graph.leaf_nodes()
        plan = executor.migration_plan(targets)
        if options["plan"]:
            for migration, backwards in plan:
                direction = "回退" if backwards else "应用"
                self.stdout.write(f"{direction} {migration.app_label}.{migration.name}")
            return

        executor.migrate(targets, plan=plan, state=None, fake_initial=True)
