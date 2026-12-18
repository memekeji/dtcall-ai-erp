from unittest.mock import patch

from django.core.management.base import CommandError
from django.test import SimpleTestCase


class PrepareDatabaseCommandTests(SimpleTestCase):
    @patch('apps.system.management.commands.prepare_database.prepare_schema')
    def test_check_is_read_only_and_validates_all_migration_state(self, prepare):
        from apps.system.management.commands.prepare_database import Command

        Command().handle(startup=False, check=True)

        prepare.assert_called_once_with(apply=False)

    @patch('apps.system.management.commands.prepare_database.prepare_schema')
    def test_check_reports_schema_validation_failure(self, prepare):
        from apps.system.management.commands.prepare_database import Command

        prepare.side_effect = CommandError('数据库仍有未完成迁移')
        with self.assertRaisesMessage(CommandError, '数据库仍有未完成迁移'):
            Command().handle(startup=False, check=True)

    def test_check_cannot_be_combined_with_startup_migration(self):
        from apps.system.management.commands.prepare_database import Command

        with self.assertRaisesMessage(CommandError, '--check 不能与 --startup 同时使用'):
            Command().handle(startup=True, check=True)
