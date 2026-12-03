from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db.models import Q
from django.utils import timezone

from apps.oa.models import VisitorAppointment
from apps.oa.workforce import local_time, notify_overdue_visitor
from apps.payroll.models import PayrollPeriod
from apps.payroll.services import generate_period_drafts
from apps.system.middleware.deployment_license import writes_allowed


class Command(BaseCommand):
    help = '生成到期且启用自动生成的工资草稿，并向被访人发送访客逾期提醒'

    def handle(self, *args, **options):
        if not writes_allowed():
            return
        now = timezone.now()
        today = local_time(now).date()
        periods = PayrollPeriod.objects.filter(auto_generate=True, status=PayrollPeriod.STATUS_OPEN).filter(
            Q(year__lt=today.year) | Q(year=today.year, month__lt=today.month),
        ).values_list('pk', flat=True)
        visits = VisitorAppointment.objects.filter(status=VisitorAppointment.Status.ARRIVED, ends_at__lt=now,
                                                    reminded_at__isnull=True).values_list('pk', flat=True)
        failed = 0
        for visit_id in list(visits):
            notify_overdue_visitor(visit_id)
        for period_id in list(periods):
            try:
                result = generate_period_drafts(period_id, automatic=True)
            except ValidationError as exc:
                self.stderr.write(f'工资期间 {period_id} 暂缓生成：{"；".join(exc.messages)}')
                failed += 1
            else:
                self.stdout.write(f'工资期间 {period_id} 已生成 {len(result)} 份草稿')
        if failed:
            raise CommandError(f'{failed} 个工资期间等待处理，下次运行重试')
