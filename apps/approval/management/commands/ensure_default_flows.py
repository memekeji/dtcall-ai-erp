from django.core.management.base import BaseCommand

from apps.approval.services.default_flows import ensure_default_flows


class Command(BaseCommand):
    help = '幂等创建并修复系统默认业务审批流程'

    def handle(self, *args, **options):
        flows = ensure_default_flows()
        self.stdout.write(self.style.SUCCESS(
            f'已确认 {len(flows)} 个系统默认业务审批流程'))
