"""管理命令：手动触发生日祝福任务（与 Celery task 共用同一核心逻辑）。

用法::

    python manage.py send_birthday_greetings

"""
from django.core.management.base import BaseCommand

from apps.message.tasks import _run_send_birthday_greetings


class Command(BaseCommand):
    help = '向当天生日员工发送站内祝福消息（幂等，重复执行安全）'

    def handle(self, *args, **options):
        result = _run_send_birthday_greetings()
        self.stdout.write(
            self.style.SUCCESS(
                '生日祝福任务完成: date=%(date)s sent=%(sent)d '
                'skipped=%(skipped)d errors=%(errors)d' % result
            )
        )
