import json
import os
import socket
import time

from django.core.management.base import BaseCommand

from apps.customer.crm.automation import process_pending_events
from apps.customer.crm.customer_success import process_order_expiry_reminders
from apps.finance.services import process_finance_due_reminders


class Command(BaseCommand):
    help = '处理CRM事务事件和自动化规则'

    def add_arguments(self, parser):
        parser.add_argument('--once', action='store_true', help='只处理一个批次')
        parser.add_argument('--limit', type=int, default=100, help='每批最大事件数')
        parser.add_argument('--retry-failed', action='store_true', help='包含可重试失败事件')
        parser.add_argument('--dry-run', action='store_true', help='仅校验匹配，不认领或执行')
        parser.add_argument('--sleep', type=float, default=2.0, help='空闲轮询间隔秒数')
        parser.add_argument('--reminder-interval', type=float, default=300.0, help='订单到期提醒扫描间隔秒数')

    def handle(self, *args, **options):
        worker_id = f'{socket.gethostname()}:{os.getpid()}'
        next_reminder_check = 0.0
        while True:
            result = process_pending_events(
                limit=options['limit'],
                worker_id=worker_id,
                retry_failed=options['retry_failed'],
                dry_run=options['dry_run'],
            )
            payload = result.as_dict()
            now = time.monotonic()
            if not options['dry_run'] and now >= next_reminder_check:
                payload['order_reminders'] = process_order_expiry_reminders(limit=options['limit'])
                payload['finance_reminders'] = process_finance_due_reminders(limit=options['limit'])
                next_reminder_check = now + max(60.0, options['reminder_interval'])
            self.stdout.write(json.dumps(payload, ensure_ascii=False))
            if options['once'] or options['dry_run']:
                break
            if result.claimed == 0:
                time.sleep(max(0.1, options['sleep']))
