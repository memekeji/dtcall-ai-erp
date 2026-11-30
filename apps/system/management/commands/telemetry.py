from django.core.management.base import BaseCommand

from apps.system.deployment import set_telemetry, sync_once


class Command(BaseCommand):
    help = '禁用使用统计并清除统计状态；保留部署 UUID 和授权。'

    def add_arguments(self, parser):
        parser.add_argument('action', choices=['disable', 'unlock'])

    def handle(self, **options):
        if options['action'] == 'unlock':
            set_telemetry(False, cli_lock=False)
            self.stdout.write('命令行锁已解除，统计仍关闭；须在系统设置中重新确认。')
            return
        state = set_telemetry(False, cli_lock=True)
        if state.delete_pending:
            sync_once()
            state.refresh_from_db()
        self.stdout.write('使用统计已关闭，本地统计状态已清除。')
        if state.delete_pending:
            self.stdout.write('官网统计数据待清除，将在恢复联网后重试。')
