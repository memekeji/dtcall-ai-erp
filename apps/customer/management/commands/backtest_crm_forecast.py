import json
from datetime import date

from django.core.management.base import BaseCommand, CommandError

from apps.customer.crm.forecasting import backtest_forecast


class Command(BaseCommand):
    help = '按不可变快照回测 CRM 销售预测基线'

    def add_arguments(self, parser):
        parser.add_argument('--start', required=True, help='开始日期，格式 YYYY-MM-DD')
        parser.add_argument('--end', required=True, help='结束日期，格式 YYYY-MM-DD')

    def handle(self, *args, **options):
        try:
            start_date = date.fromisoformat(options['start'])
            end_date = date.fromisoformat(options['end'])
            report = backtest_forecast(start_date=start_date, end_date=end_date)
        except ValueError as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(json.dumps(report, ensure_ascii=False, indent=2, default=str))
