from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from apps.system.services.backup_service import BackupService


class Command(BaseCommand):
    help = '同步创建并校验一个完整数据库备份'

    def add_arguments(self, parser):
        parser.add_argument('--name', type=str)
        parser.add_argument('--type', type=str, default='full')
        parser.add_argument('--description', type=str, default='')

    def handle(self, *args, **options):
        creator = get_user_model().objects.filter(is_superuser=True).first()
        try:
            backup = BackupService().create_backup(
                name=options['name'] or '手工命令备份',
                backup_type=options['type'],
                description=options['description'],
                creator=creator,
            )
        except Exception as exc:
            raise CommandError(f'备份失败：{exc}') from exc
        self.stdout.write(self.style.SUCCESS(
            f'备份成功：{backup.name}，SHA-256：{backup.checksum_sha256}'
        ))
