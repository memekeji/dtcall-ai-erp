import logging

from django.core.management.base import BaseCommand

from apps.system.models import BackupPolicy
from apps.system.services.backup_service import run_due_policy


logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = '执行所有到期且尚未生成的自动备份策略'

    def handle(self, *args, **options):
        policies = BackupPolicy.objects.filter(is_active=True).select_related('creator')
        if not policies.exists():
            self.stdout.write(self.style.WARNING('没有启用的备份策略'))
            return

        completed = 0
        skipped = 0
        failed = 0
        for policy in policies:
            try:
                backup = run_due_policy(policy)
                if backup is None:
                    skipped += 1
                    self.stdout.write(f'跳过已执行槽：{policy.name}')
                else:
                    completed += 1
                    self.stdout.write(self.style.SUCCESS(
                        f'备份成功：{backup.name}（{backup.file_size} 字节）'
                    ))
            except Exception as exc:
                failed += 1
                logger.exception('自动备份策略执行失败：%s', policy.name)
                self.stderr.write(self.style.ERROR(f'备份失败：{policy.name}：{exc}'))

        self.stdout.write(
            f'自动备份完成：成功 {completed}，跳过 {skipped}，失败 {failed}'
        )
        if failed:
            raise RuntimeError(f'{failed} 个自动备份策略执行失败')
