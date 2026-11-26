from datetime import date

from django.core.management.base import BaseCommand, CommandError

from apps.customer.crm.forecasting import create_forecast_snapshots


class Command(BaseCommand):
    help = '为活动商机生成不可变 CRM 销售预测快照'

    def add_arguments(self, parser):
        parser.add_argument('--date', dest='snapshot_date', help='快照日期，格式 YYYY-MM-DD')

    def handle(self, *args, **options):
        try:
            snapshot_date = date.fromisoformat(options['snapshot_date']) if options['snapshot_date'] else date.today()
        except ValueError as exc:
            raise CommandError('快照日期必须使用 YYYY-MM-DD 格式') from exc
        created = create_forecast_snapshots(snapshot_date=snapshot_date)
        self.stdout.write(self.style.SUCCESS(f'{snapshot_date.isoformat()} 新增 {len(created)} 条预测快照'))
