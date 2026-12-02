from django.core.management.base import BaseCommand

from apps.system.schema_startup import prepare_schema


class Command(BaseCommand):
    help = '备份已有数据库，执行待应用迁移并记录结构版本'

    def add_arguments(self, parser):
        parser.add_argument('--startup', action='store_true')

    def handle(self, *args, **options):
        if options['startup']:
            from apps.system.database_setup import initialize_database_on_startup
            initialize_database_on_startup()
        else:
            prepare_schema()
